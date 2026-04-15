import hashlib
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.account import Account
from app.models.job import WarmupJob
from app.models.user import User
from app.schemas.account import AccountCreate, AccountResponse, AccountUpdate
from app.schemas.job import JobResponse, build_job_response
from app.services.auth import get_current_user, require_manager_or_admin
from app.services.account_safety import (
    build_account_safety_warnings,
    get_account_block_reason,
)
from app.services.personas import build_persona_config
from app.services.scheduler_runtime import (
    schedule_account,
    unschedule_account,
    create_daily_warmup_plan,
)
from app.services.settings_service import is_global_pause_active

router = APIRouter(prefix="/api/accounts", tags=["accounts"])

# Fields that require rescheduling when changed
_RESCHEDULE_FIELDS = {
    "timezone",
    "active_window_start",
    "active_window_end",
    "active_days",
    "persona_type",
}


def _serialize_account(account: Account) -> AccountResponse:
    return AccountResponse.model_validate(
        {
            **account.__dict__,
            "safety_warnings": build_account_safety_warnings(account),
        }
    )


def _assert_valid_daily_like_range(
    min_value: int | None,
    max_value: int | None,
) -> None:
    if min_value is None or max_value is None:
        return
    if min_value < 0 or max_value < 0:
        raise HTTPException(
            status_code=422,
            detail="Daily like target values must be non-negative",
        )
    if min_value > max_value:
        raise HTTPException(
            status_code=422,
            detail="Daily like target min must be less than or equal to max",
        )


@router.post("", response_model=AccountResponse, status_code=201)
async def create_account(
    payload: AccountCreate,
    _user: User = Depends(require_manager_or_admin),
    db: AsyncSession = Depends(get_db),
) -> AccountResponse:
    persona_seed = hashlib.sha256(
        (payload.multilogin_profile_id + uuid4().hex).encode()
    ).hexdigest()
    persona_config = build_persona_config(payload.persona_type)
    preferred_window = persona_config.get("preferred_active_window", {})
    active_window_start = payload.active_window_start
    active_window_end = payload.active_window_end
    if "active_window_start" not in payload.model_fields_set:
        active_window_start = preferred_window.get("start", active_window_start)
    if "active_window_end" not in payload.model_fields_set:
        active_window_end = preferred_window.get("end", active_window_end)

    account = Account(
        name=payload.name,
        email=payload.email,
        multilogin_profile_id=payload.multilogin_profile_id,
        multilogin_folder_id=payload.multilogin_folder_id,
        timezone=payload.timezone,
        active_window_start=active_window_start,
        active_window_end=active_window_end,
        active_days=payload.active_days,
        daily_like_target_min=payload.daily_like_target_min,
        daily_like_target_max=payload.daily_like_target_max,
        persona_type=payload.persona_type,
        persona_config=persona_config,
        persona_seed=persona_seed,
    )
    db.add(account)
    await db.flush()
    await db.refresh(account)

    # Schedule the new account
    schedule_account(account)

    return _serialize_account(account)


@router.get("", response_model=list[AccountResponse])
async def list_accounts(
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AccountResponse]:
    result = await db.execute(select(Account).order_by(Account.created_at.desc()))
    return [_serialize_account(account) for account in result.scalars().all()]


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: UUID,
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AccountResponse:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return _serialize_account(account)


@router.put("/{account_id}", response_model=AccountResponse)
async def update_account(
    account_id: UUID,
    payload: AccountUpdate,
    _user: User = Depends(require_manager_or_admin),
    db: AsyncSession = Depends(get_db),
) -> AccountResponse:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    update_data = payload.model_dump(exclude_unset=True)
    needs_reschedule = bool(_RESCHEDULE_FIELDS & update_data.keys())
    status_changed = "status" in update_data

    effective_daily_like_target_min = update_data.get(
        "daily_like_target_min",
        account.daily_like_target_min,
    )
    effective_daily_like_target_max = update_data.get(
        "daily_like_target_max",
        account.daily_like_target_max,
    )
    _assert_valid_daily_like_range(
        effective_daily_like_target_min,
        effective_daily_like_target_max,
    )

    if "persona_type" in update_data:
        account.persona_type = update_data["persona_type"]
        account.persona_config = build_persona_config(account.persona_type)
        update_data.pop("persona_type")
        if "active_window_start" not in payload.model_fields_set:
            update_data["active_window_start"] = account.persona_config["preferred_active_window"]["start"]
        if "active_window_end" not in payload.model_fields_set:
            update_data["active_window_end"] = account.persona_config["preferred_active_window"]["end"]
        needs_reschedule = True

    if update_data.get("status") == "active":
        block_reason = get_account_block_reason(account)
        if block_reason:
            raise HTTPException(status_code=400, detail=block_reason)

    for field, value in update_data.items():
        setattr(account, field, value)

    await db.flush()
    await db.refresh(account)

    # Handle scheduling changes
    if status_changed:
        if account.status == "active":
            schedule_account(account)
        else:
            unschedule_account(account.id)
    elif needs_reschedule and account.status == "active":
        schedule_account(account)

    return _serialize_account(account)


@router.delete("/{account_id}", status_code=204)
async def delete_account(
    account_id: UUID,
    _user: User = Depends(require_manager_or_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    # Remove from scheduler before deleting
    unschedule_account(account.id)

    await db.delete(account)


@router.get("/{account_id}/jobs", response_model=list[JobResponse])
async def list_account_jobs(
    account_id: UUID,
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[JobResponse]:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    result = await db.execute(
        select(WarmupJob)
        .where(WarmupJob.account_id == account_id)
        .order_by(WarmupJob.scheduled_at.desc())
    )
    jobs = result.scalars().all()
    return [
        build_job_response(job, account)
        for job in jobs
    ]


@router.post("/{account_id}/schedule", status_code=200)
async def manual_schedule(
    account_id: UUID,
    immediate: bool = False,
    _user: User = Depends(require_manager_or_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Manually trigger creating today's warmup plan for an account.

    Pass ?immediate=true to set the first pending job's scheduled_at
    to now so the dispatcher picks it up on the next cycle.
    """
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.status != "active":
        raise HTTPException(status_code=400, detail="Account is not active")

    block_reason = get_account_block_reason(account)
    if block_reason:
        raise HTTPException(status_code=400, detail=block_reason)
    if await is_global_pause_active(db, datetime.now(timezone.utc)):
        raise HTTPException(status_code=400, detail="Global circuit breaker is active")

    await create_daily_warmup_plan(str(account_id))

    if immediate:
        # Stamp the first pending job with scheduled_at = now for immediate dispatch
        from app.database import AsyncSessionLocal as _SessionLocal
        async with _SessionLocal() as sess:
            result = await sess.execute(
                select(WarmupJob)
                .where(
                    WarmupJob.account_id == account_id,
                    WarmupJob.status == "pending",
                )
                .order_by(WarmupJob.scheduled_at.asc())
                .limit(1)
            )
            job = result.scalars().first()
            if job:
                job.scheduled_at = datetime.now(timezone.utc)
            await sess.commit()

    return {"status": "ok", "message": f"Daily plan created for {account.name}"}


@router.post("/{account_id}/pause", status_code=200)
async def pause_account(
    account_id: UUID,
    _user: User = Depends(require_manager_or_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Pause an account: remove scheduled jobs, set status to paused."""
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    account.status = "paused"
    unschedule_account(account.id)

    await db.flush()
    await db.refresh(account)
    return {"status": "ok", "message": f"Account {account.name} paused"}


@router.post("/{account_id}/resume", status_code=200)
async def resume_account(
    account_id: UUID,
    _user: User = Depends(require_manager_or_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Resume an account: reschedule, set status to active."""
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    block_reason = get_account_block_reason(account)
    if block_reason:
        raise HTTPException(status_code=400, detail=block_reason)

    account.status = "active"
    schedule_account(account)

    await db.flush()
    await db.refresh(account)
    return {"status": "ok", "message": f"Account {account.name} resumed"}


@router.post("/{account_id}/verify-login", status_code=200)
async def verify_login(
    account_id: UUID,
    _user: User = Depends(require_manager_or_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Dispatch a lightweight login-check job to the worker."""
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    job = WarmupJob(
        account_id=account_id,
        status="pending",
        scheduled_at=datetime.now(timezone.utc),
        planned_actions={"job_type": "login_check"},
    )
    db.add(job)
    await db.flush()
    await db.refresh(job)

    return {"status": "ok", "job_id": str(job.id), "message": "Login check dispatched"}
