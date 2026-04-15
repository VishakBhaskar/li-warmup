import asyncio
import hashlib
import logging
import random
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import func, select

from app.database import AsyncSessionLocal
from app.models.account import Account
from app.models.job import WarmupJob
from app.services.account_safety import get_account_block_reason
from app.services.personas import build_persona_config
from app.services.settings_service import (
    get_session_timeout_minutes,
    is_global_pause_active,
)

logger = logging.getLogger(__name__)

scheduler: AsyncIOScheduler | None = None

RAMP_TABLE: dict[int, dict[str, tuple[int, int]]] = {
    1: {
        "scroll": (3, 6),
        "view_profile": (0, 0),
        "like": (0, 0),
        "sessions": (1, 1),
    },
    2: {
        "scroll": (4, 7),
        "view_profile": (1, 3),
        "like": (0, 1),
        "sessions": (1, 2),
    },
    3: {
        "scroll": (5, 9),
        "view_profile": (2, 5),
        "like": (1, 3),
        "sessions": (2, 2),
    },
    4: {
        "scroll": (6, 11),
        "view_profile": (3, 6),
        "like": (2, 4),
        "sessions": (2, 3),
    },
}

SESSION_DURATION_TABLE: dict[int, tuple[int, int]] = {
    1: (8, 14),
    2: (10, 18),
    3: (12, 24),
    4: (15, 30),
}


def _clamp_week(week: int) -> int:
    return max(1, min(4, week))


def _resolve_persona_profile(
    account: Account | None,
    persona_profile: dict[str, Any] | None,
) -> dict[str, Any]:
    if isinstance(persona_profile, dict) and persona_profile:
        return persona_profile
    if account and isinstance(account.persona_config, dict) and account.persona_config:
        return account.persona_config
    persona_type = account.persona_type if account else None
    return build_persona_config(persona_type)


def _day_bounds_for_account(
    when_utc: datetime,
    timezone_name: str,
) -> tuple[datetime, datetime, datetime]:
    tz = ZoneInfo(timezone_name)
    account_now = when_utc.astimezone(tz)
    day_start_local = account_now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end_local = day_start_local + timedelta(days=1)
    return (
        account_now,
        day_start_local.astimezone(timezone.utc),
        day_end_local.astimezone(timezone.utc),
    )


def _weekday_skip_probability(week: int, persona_profile: dict[str, Any]) -> float:
    policy = persona_profile.get("skip_day_policy", {})
    after_week = int(policy.get("after_week", 99))
    if week < after_week:
        return 0.0
    probability = policy.get("weekday_skip_probability", 0.0)
    try:
        value = float(probability)
    except (TypeError, ValueError):
        value = 0.0
    return max(0.0, min(0.6, value))


def should_skip_day(
    week: int,
    weekday: int,
    rng: random.Random,
    persona_profile: dict[str, Any] | None = None,
) -> bool:
    persona = _resolve_persona_profile(None, persona_profile or {})
    if weekday == 5:
        probability = 1.0 - float(
            persona.get("weekend_policy", {}).get("sat_run_probability", 0.25)
        )
        return rng.random() < max(0.0, min(1.0, probability))
    if weekday == 6:
        probability = 1.0 - float(
            persona.get("weekend_policy", {}).get("sun_run_probability", 0.10)
        )
        return rng.random() < max(0.0, min(1.0, probability))
    return rng.random() < _weekday_skip_probability(week, persona)


def _weekend_intensity_multiplier(weekday: int, persona_profile: dict[str, Any]) -> float:
    if weekday < 5:
        return 1.0
    weekend_policy = persona_profile.get("weekend_policy", {})
    value = weekend_policy.get("intensity_multiplier", 0.65)
    try:
        intensity = float(value)
    except (TypeError, ValueError):
        intensity = 0.65
    return max(0.35, min(1.0, intensity))


def _count_with_variance(
    lo: int,
    hi: int,
    rng: random.Random,
    multiplier: float = 1.0,
) -> int:
    if hi <= 0:
        return 0
    base = rng.randint(lo, hi)
    variance = rng.uniform(0.85, 1.15)
    return max(0, round(base * variance * multiplier))


def _session_duration_minutes(
    week: int,
    rng: random.Random,
    persona_profile: dict[str, Any],
) -> int:
    week_lo, week_hi = SESSION_DURATION_TABLE.get(_clamp_week(week), SESSION_DURATION_TABLE[4])
    persona_range = persona_profile.get("session_duration_minutes_range", [week_lo, week_hi])
    try:
        persona_lo = int(persona_range[0])
        persona_hi = int(persona_range[1])
    except (IndexError, TypeError, ValueError):
        persona_lo, persona_hi = week_lo, week_hi

    blended_lo = max(week_lo, round((week_lo * 2 + persona_lo) / 3))
    blended_hi = max(blended_lo, round((week_hi * 2 + persona_hi) / 3))
    return rng.randint(blended_lo, min(40, blended_hi))


def _plan_session_action_counts(
    week: int,
    rng: random.Random,
    persona_profile: dict[str, Any],
) -> dict[str, int]:
    safe_week = _clamp_week(week)
    persona = _resolve_persona_profile(None, persona_profile or {})
    ramp = RAMP_TABLE.get(safe_week, RAMP_TABLE[4])

    like_rate = persona.get("like_rate", 0.2)
    try:
        like_multiplier = 0.8 + (float(like_rate) * 0.8)
    except (TypeError, ValueError):
        like_multiplier = 1.0

    scroll_count = _count_with_variance(*ramp["scroll"], rng=rng)
    view_count = _count_with_variance(*ramp["view_profile"], rng=rng, multiplier=0.95)
    like_capacity = _count_with_variance(*ramp["like"], rng=rng, multiplier=like_multiplier)

    if safe_week == 1:
        view_count = 0
        like_capacity = 0

    return {
        "scroll": scroll_count,
        "view_profile": view_count,
        "like_capacity": like_capacity,
        "session_duration_target_minutes": _session_duration_minutes(
            safe_week,
            rng,
            persona,
        ),
    }


def _append_block(
    blocks: list[dict[str, Any]],
    block_type: str,
    actions: list[dict[str, Any]],
) -> None:
    filtered = [action for action in actions if action.get("count", 0) > 0]
    if filtered:
        blocks.append({"block_type": block_type, "actions": filtered})


def _build_session_plan_from_counts(
    rng: random.Random,
    scroll_count: int,
    view_count: int,
    like_count: int,
    session_duration_target_minutes: int,
) -> dict[str, Any]:
    idle_count = max(2, 1 + round((scroll_count + view_count + like_count) / 2))
    start_scrolls = min(scroll_count, 2 if scroll_count > 2 else 1)
    end_scrolls = 1 if scroll_count - start_scrolls > 1 else 0
    start_idles = 1 if idle_count > 0 else 0
    end_idles = 1 if idle_count - start_idles > 0 else 0

    remaining_scrolls = max(0, scroll_count - start_scrolls - end_scrolls)
    remaining_idles = max(0, idle_count - start_idles - end_idles)

    engagement_actions = (["view_profile"] * view_count) + (["like"] * like_count)
    rng.shuffle(engagement_actions)

    blocks: list[dict[str, Any]] = []
    _append_block(
        blocks,
        "passive_start",
        [
            {"type": "scroll", "count": start_scrolls},
            {"type": "idle", "count": start_idles},
        ],
    )

    for idx, action_type in enumerate(engagement_actions):
        pre_actions: list[dict[str, Any]] = []
        if remaining_scrolls > 0 and (idx == 0 or rng.random() < 0.75):
            pre_actions.append({"type": "scroll", "count": 1})
            remaining_scrolls -= 1
        elif remaining_idles > 0 and rng.random() < 0.5:
            pre_actions.append({"type": "idle", "count": 1})
            remaining_idles -= 1
        _append_block(blocks, "passive_mid", pre_actions)

        _append_block(
            blocks,
            "engagement",
            [{"type": action_type, "count": 1}],
        )

        post_actions: list[dict[str, Any]] = []
        if remaining_idles > 0:
            post_actions.append({"type": "idle", "count": 1})
            remaining_idles -= 1
        if remaining_scrolls > 0 and rng.random() < 0.55:
            post_actions.append({"type": "scroll", "count": 1})
            remaining_scrolls -= 1
        _append_block(blocks, "passive_mid", post_actions)

    if remaining_scrolls > 0 or remaining_idles > 0:
        _append_block(
            blocks,
            "passive_mid",
            [
                {"type": "scroll", "count": remaining_scrolls},
                {"type": "idle", "count": remaining_idles},
            ],
        )

    _append_block(
        blocks,
        "passive_end",
        [
            {"type": "scroll", "count": end_scrolls},
            {"type": "idle", "count": end_idles},
        ],
    )

    return {
        "version": 2,
        "blocks": blocks,
        "max_totals": {
            "scroll": scroll_count,
            "view_profile": view_count,
            "like": like_count,
            "idle": idle_count,
        },
        "session_duration_target_minutes": session_duration_target_minutes,
        "constraints": {
            "passive_start_required": True,
            "passive_end_required": True,
            "checkpoint_checks_enabled": True,
        },
    }


def resolve_daily_like_target(
    configured_min: int,
    configured_max: int,
    total_capacity: int,
    rng: random.Random,
) -> int:
    safe_min = max(0, int(configured_min))
    safe_max = max(safe_min, int(configured_max))
    if total_capacity <= 0 or safe_max <= 0:
        return 0
    configured_target = rng.randint(safe_min, safe_max)
    return min(configured_target, total_capacity)


def _allocate_daily_like_targets(
    session_capacities: list[int],
    selected_daily_like_target: int,
    rng: random.Random,
) -> list[int]:
    allocations = [0 for _ in session_capacities]
    remaining = max(0, selected_daily_like_target)
    eligible = [index for index, capacity in enumerate(session_capacities) if capacity > 0]

    while remaining > 0 and eligible:
        weighted_pool: list[int] = []
        for index in eligible:
            weighted_pool.extend(
                [index] * max(1, session_capacities[index] - allocations[index])
            )
        if not weighted_pool:
            break

        chosen_index = weighted_pool[rng.randrange(len(weighted_pool))]
        allocations[chosen_index] += 1
        remaining -= 1
        eligible = [
            index
            for index in eligible
            if allocations[index] < session_capacities[index]
        ]

    return allocations


def plan_session_actions(
    week: int,
    rng: random.Random,
    persona_profile: dict[str, Any] | None = None,
    like_target: int | None = None,
) -> dict[str, Any]:
    persona = _resolve_persona_profile(None, persona_profile or {})
    counts = _plan_session_action_counts(week, rng, persona)
    like_count = counts["like_capacity"]
    if like_target is not None:
        like_count = max(0, min(like_count, int(like_target)))

    return _build_session_plan_from_counts(
        rng=rng,
        scroll_count=counts["scroll"],
        view_count=counts["view_profile"],
        like_count=like_count,
        session_duration_target_minutes=counts["session_duration_target_minutes"],
    )


def _session_count_for_day(
    week: int,
    weekday: int,
    rng: random.Random,
    persona_profile: dict[str, Any],
) -> int:
    lo, hi = RAMP_TABLE.get(_clamp_week(week), RAMP_TABLE[4])["sessions"]
    count = rng.randint(lo, hi)
    if weekday >= 5:
        count = max(1, round(count * _weekend_intensity_multiplier(weekday, persona_profile)))
    return max(1, count)


async def create_daily_warmup_plan(account_id: str) -> None:
    uid = UUID(account_id)
    logger.info("Creating daily warmup plan for account %s", account_id)

    async with AsyncSessionLocal() as db:
        account = await db.get(Account, uid)
        if not account:
            logger.warning("Account %s not found, skipping plan", account_id)
            return
        if account.status != "active":
            logger.info("Account %s status=%s, skipping plan", account_id, account.status)
            return

        block_reason = get_account_block_reason(account)
        if block_reason:
            logger.info("Account %s blocked from planning: %s", account_id, block_reason)
            return

        now_utc = datetime.now(timezone.utc)
        account_now, today_start, today_end = _day_bounds_for_account(now_utc, account.timezone)

        existing = await db.execute(
            select(WarmupJob).where(
                WarmupJob.account_id == uid,
                WarmupJob.scheduled_at >= today_start,
                WarmupJob.scheduled_at < today_end,
            )
        )
        if existing.scalars().first() is not None:
            logger.info("Account %s already has jobs for %s", account_id, account_now.date())
            return

        today_str = account_now.date().isoformat()
        daily_seed = hashlib.sha256(f"{account.persona_seed}:{today_str}".encode()).hexdigest()
        rng = random.Random(int(daily_seed, 16))
        persona_profile = _resolve_persona_profile(account, None)
        week = _clamp_week(account.warmup_week)

        if should_skip_day(week, account_now.weekday(), rng, persona_profile):
            db.add(
                WarmupJob(
                    account_id=uid,
                    status="skipped",
                    scheduled_at=now_utc,
                    planned_actions={
                        "version": 2,
                        "reason": "persona_skip_day",
                        "persona_type": account.persona_type,
                    },
                )
            )
            await db.commit()
            logger.info("Account %s skipped for today by persona policy", account_id)
            return

        num_sessions = _session_count_for_day(
            week=week,
            weekday=account_now.weekday(),
            rng=rng,
            persona_profile=persona_profile,
        )

        target_rng_seed = hashlib.sha256(
            f"{daily_seed}:daily-like-target".encode()
        ).hexdigest()
        target_rng = random.Random(int(target_rng_seed, 16))

        allocation_rng_seed = hashlib.sha256(
            f"{daily_seed}:daily-like-allocation".encode()
        ).hexdigest()
        allocation_rng = random.Random(int(allocation_rng_seed, 16))

        window_hours = account.active_window_end - account.active_window_start
        if window_hours <= 0:
            window_hours = 8

        session_blueprints: list[dict[str, Any]] = []
        for index in range(num_sessions):
            session_seed = hashlib.sha256(f"{daily_seed}:session:{index}".encode()).hexdigest()
            session_rng = random.Random(int(session_seed, 16))

            center_fraction = (index + 0.5) / num_sessions
            center_hour = account.active_window_start + (center_fraction * window_hours)
            offset_minutes = session_rng.gauss(0, 18)
            scheduled_hour = max(
                account.active_window_start,
                min(account.active_window_end - 0.35, center_hour + (offset_minutes / 60)),
            )

            scheduled_time = account_now.replace(
                hour=int(scheduled_hour),
                minute=int((scheduled_hour % 1) * 60),
                second=session_rng.randint(0, 59),
                microsecond=0,
            )

            session_counts = _plan_session_action_counts(
                week=week,
                rng=session_rng,
                persona_profile=persona_profile,
            )
            session_blueprints.append(
                {
                    "index": index,
                    "scheduled_time": scheduled_time.astimezone(timezone.utc),
                    "rng": session_rng,
                    "counts": session_counts,
                }
            )

        total_daily_like_capacity = sum(
            blueprint["counts"]["like_capacity"] for blueprint in session_blueprints
        )
        selected_daily_like_target = resolve_daily_like_target(
            account.daily_like_target_min,
            account.daily_like_target_max,
            total_daily_like_capacity,
            target_rng,
        )
        session_like_targets = _allocate_daily_like_targets(
            [
                blueprint["counts"]["like_capacity"]
                for blueprint in session_blueprints
            ],
            selected_daily_like_target,
            allocation_rng,
        )

        for blueprint, session_like_target in zip(
            session_blueprints,
            session_like_targets,
            strict=False,
        ):
            session_counts = blueprint["counts"]
            planned = _build_session_plan_from_counts(
                rng=blueprint["rng"],
                scroll_count=session_counts["scroll"],
                view_count=session_counts["view_profile"],
                like_count=session_like_target,
                session_duration_target_minutes=session_counts[
                    "session_duration_target_minutes"
                ],
            )
            planned["job_type"] = "warmup_session"
            planned["persona_type"] = account.persona_type
            planned["persona_profile"] = persona_profile
            planned["plan_date_local"] = today_str
            planned["session_index"] = int(blueprint["index"]) + 1
            planned["session_count"] = num_sessions
            planned["daily_like_target_min"] = account.daily_like_target_min
            planned["daily_like_target_max"] = account.daily_like_target_max
            planned["daily_like_target_selected"] = selected_daily_like_target
            planned["daily_like_target_capacity"] = total_daily_like_capacity
            planned["session_like_target"] = session_like_target

            db.add(
                WarmupJob(
                    account_id=uid,
                    status="pending",
                    scheduled_at=blueprint["scheduled_time"],
                    planned_actions=planned,
                )
            )

        await db.commit()
        logger.info(
            "Created %d warmup sessions for account %s (week=%d persona=%s daily_like_target=%d capacity=%d)",
            num_sessions,
            account_id,
            week,
            account.persona_type,
            selected_daily_like_target,
            total_daily_like_capacity,
        )


_dispatch_lock = asyncio.Lock()


async def dispatch_pending_jobs() -> None:
    from app.api.worker_ws import worker_manager

    if not worker_manager.is_online or worker_manager.is_busy:
        return
    if _dispatch_lock.locked():
        return

    async with _dispatch_lock:
        now = datetime.now(timezone.utc)

        async with AsyncSessionLocal() as db:
            if await is_global_pause_active(db, now):
                logger.warning("Global circuit breaker active; dispatch paused")
                return

            result = await db.execute(
                select(WarmupJob)
                .where(WarmupJob.status == "pending", WarmupJob.scheduled_at <= now)
                .order_by(WarmupJob.scheduled_at.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job = result.scalars().first()
            if not job:
                return

            account = await db.get(Account, job.account_id)
            if not account or account.status != "active":
                job.status = "skipped"
                job.error = "Account not active at dispatch time"
                await db.commit()
                return

            block_reason = get_account_block_reason(account, now)
            if block_reason:
                job.status = "skipped"
                job.error = block_reason
                await db.commit()
                return

            job.status = "dispatched"
            job.dispatched_at = now
            await db.flush()

            _, day_start, _ = _day_bounds_for_account(now, account.timezone)
            earlier = await db.execute(
                select(func.count(WarmupJob.id)).where(
                    WarmupJob.account_id == job.account_id,
                    WarmupJob.scheduled_at >= day_start,
                    WarmupJob.scheduled_at < job.scheduled_at,
                    WarmupJob.status.in_(["dispatched", "running", "completed"]),
                )
            )
            session_index = earlier.scalar() or 0
            runtime_settings = {
                "session_timeout_minutes": await get_session_timeout_minutes(db),
                "max_concurrent": 1,
            }

            payload = {
                "type": "job",
                "payload": {
                    "job_id": str(job.id),
                    "account_id": str(job.account_id),
                    "multilogin_profile_id": account.multilogin_profile_id,
                    "multilogin_folder_id": account.multilogin_folder_id,
                    "planned_actions": job.planned_actions,
                    "warmup_week": account.warmup_week,
                    "persona_seed": account.persona_seed or "",
                    "persona_type": account.persona_type,
                    "persona_profile": account.persona_config
                    or build_persona_config(account.persona_type),
                    "account_name": account.name,
                    "session_index": session_index,
                    "runtime_settings": runtime_settings,
                },
            }

            sent = await worker_manager.send_to_worker(payload)
            if sent:
                await db.commit()
                worker_manager.is_busy = True
                worker_manager.current_job_id = job.id
                logger.info("Dispatched job %s for account %s", job.id, account.name)
                return

            job.status = "pending"
            job.dispatched_at = None
            await db.commit()
            logger.warning("Failed to send job %s to worker; reverted to pending", job.id)


async def advance_warmup_weeks() -> None:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Account).where(
                Account.status == "active",
                Account.warmup_week < 4,
            )
        )
        accounts = result.scalars().all()
        for account in accounts:
            account.warmup_week += 1
            logger.info(
                "Advanced account %s (%s) to week %d",
                account.id,
                account.name,
                account.warmup_week,
            )
        await db.commit()
        logger.info("Advanced warmup week for %d accounts", len(accounts))


def _days_to_cron(active_days: list[str]) -> str:
    day_map = {
        "mon": "mon",
        "tue": "tue",
        "wed": "wed",
        "thu": "thu",
        "fri": "fri",
        "sat": "sat",
        "sun": "sun",
    }
    parts = [day_map[day] for day in active_days if day in day_map]
    return ",".join(parts) if parts else "mon-fri"


def schedule_account(account: Account) -> None:
    if scheduler is None:
        return

    scheduler.add_job(
        create_daily_warmup_plan,
        trigger=CronTrigger(
            hour=account.active_window_start,
            minute=0,
            day_of_week=_days_to_cron(account.active_days),
            timezone=ZoneInfo(account.timezone),
            jitter=1800,
        ),
        args=[str(account.id)],
        id=f"warmup_plan_{account.id}",
        replace_existing=True,
        name=f"Daily plan: {account.name}",
    )


def unschedule_account(account_id: UUID) -> None:
    if scheduler is None:
        return
    try:
        scheduler.remove_job(f"warmup_plan_{account_id}")
    except Exception:
        pass


async def init_scheduler() -> None:
    global scheduler

    scheduler = AsyncIOScheduler(timezone="UTC")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Account).where(Account.status == "active"))
        accounts = result.scalars().all()
        for account in accounts:
            schedule_account(account)

    scheduler.add_job(
        dispatch_pending_jobs,
        trigger=IntervalTrigger(seconds=30),
        id="job_dispatcher",
        replace_existing=True,
        name="Job dispatcher",
    )
    scheduler.add_job(
        advance_warmup_weeks,
        trigger=CronTrigger(day_of_week="mon", hour=0, minute=0, timezone="UTC"),
        id="advance_warmup_weeks",
        replace_existing=True,
        name="Advance warmup weeks",
    )

    scheduler.start()
    logger.info("Scheduler started")
    await dispatch_pending_jobs()


async def shutdown_scheduler() -> None:
    global scheduler
    if scheduler is not None:
        scheduler.shutdown(wait=False)
        scheduler = None


def get_scheduled_jobs() -> list[dict[str, Any]]:
    if scheduler is None:
        return []
    return [
        {
            "id": job.id,
            "name": job.name,
            "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
            "trigger": str(job.trigger),
        }
        for job in scheduler.get_jobs()
    ]


__all__ = [
    "AsyncSessionLocal",
    "RAMP_TABLE",
    "SESSION_DURATION_TABLE",
    "advance_warmup_weeks",
    "create_daily_warmup_plan",
    "dispatch_pending_jobs",
    "get_scheduled_jobs",
    "init_scheduler",
    "plan_session_actions",
    "resolve_daily_like_target",
    "schedule_account",
    "scheduler",
    "should_skip_day",
    "shutdown_scheduler",
    "unschedule_account",
]
