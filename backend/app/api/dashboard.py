from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import cast, Date, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.database import get_db
from app.models.account import Account
from app.models.action_log import ActionLog
from app.models.job import WarmupJob
from app.models.user import User
from app.schemas.job import JobResponse, build_job_response
from app.services.auth import get_current_user

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard/summary")
async def dashboard_summary(_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    today = date.today()

    total = await db.scalar(select(func.count(Account.id)))

    active_today = await db.scalar(
        select(func.count(Account.id)).where(Account.status == "active")
    )

    jobs_completed = await db.scalar(
        select(func.count(WarmupJob.id)).where(
            WarmupJob.status == "completed",
            cast(WarmupJob.completed_at, Date) == today,
        )
    )

    return {
        "total_accounts": total or 0,
        "active_today": active_today or 0,
        "jobs_completed_today": jobs_completed or 0,
    }


@router.get("/dashboard/today-schedule", response_model=list[JobResponse])
async def today_schedule(
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[JobResponse]:
    today = date.today()

    stmt = (
        select(WarmupJob)
        .options(joinedload(WarmupJob.account))
        .where(cast(WarmupJob.scheduled_at, Date) == today)
        .order_by(WarmupJob.scheduled_at.asc())
    )
    result = await db.execute(stmt)
    jobs = result.scalars().unique().all()

    return [build_job_response(job) for job in jobs]


@router.get("/accounts/{account_id}/stats")
async def account_stats(
    account_id: UUID, _user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    """Return daily action counts for the past 14 days."""
    from datetime import timedelta

    end = date.today()
    start = end - timedelta(days=13)

    stmt = (
        select(
            cast(ActionLog.executed_at, Date).label("day"),
            ActionLog.action_type,
            func.count().label("count"),
        )
        .where(
            ActionLog.account_id == account_id,
            cast(ActionLog.executed_at, Date) >= start,
            cast(ActionLog.executed_at, Date) <= end,
        )
        .group_by(cast(ActionLog.executed_at, Date), ActionLog.action_type)
        .order_by(cast(ActionLog.executed_at, Date))
    )

    result = await db.execute(stmt)
    rows = result.all()

    # Build a map: date -> {action_type: count}
    daily: dict[date, dict[str, int]] = {}
    for d in range(14):
        day = start + timedelta(days=d)
        daily[day] = {"date": day.isoformat(), "likes": 0, "views": 0, "scrolls": 0}

    for row in rows:
        day = row.day
        if day in daily:
            action = row.action_type
            if action == "like":
                daily[day]["likes"] = row.count
            elif action == "view_profile":
                daily[day]["views"] = row.count
            elif action == "scroll":
                daily[day]["scrolls"] = row.count

    return list(daily.values())
