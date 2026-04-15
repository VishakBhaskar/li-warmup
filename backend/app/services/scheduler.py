import asyncio
import hashlib
import logging
import random
from datetime import datetime, timezone, timedelta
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

logger = logging.getLogger(__name__)

scheduler: AsyncIOScheduler | None = None

# ── Warmup ramp table ──────────────────────────────────────────────
RAMP_TABLE: dict[int, dict[str, tuple[int, int]]] = {
    1: {"scrolls": (2, 4), "views": (1, 3), "likes": (0, 2)},
    2: {"scrolls": (3, 6), "views": (3, 6), "likes": (2, 5)},
    3: {"scrolls": (4, 8), "views": (5, 10), "likes": (4, 8)},
    4: {"scrolls": (5, 10), "views": (8, 15), "likes": (6, 12)},
}

SESSION_DURATION_TABLE: dict[int, tuple[int, int]] = {
    1: (5, 12),
    2: (10, 18),
    3: (12, 22),
    4: (15, 30),
}


def plan_session_actions(week: int, rng: random.Random) -> dict[str, Any]:
    """Plan actions for a single warmup session."""
    ramp = RAMP_TABLE.get(week, RAMP_TABLE[4])
    dur_range = SESSION_DURATION_TABLE.get(week, SESSION_DURATION_TABLE[4])

    counts: dict[str, int] = {}
    for action, (lo, hi) in ramp.items():
        base = rng.randint(lo, hi)
        variance = rng.uniform(0.75, 1.25)
        counts[action] = max(0, round(base * variance))

    action_order: list[str] = []
    for action, count in counts.items():
        action_type = {"scrolls": "scroll", "views": "view_profile", "likes": "like"}[action]
        action_order.extend([action_type] * count)

    num_idles = rng.randint(1, max(1, len(action_order) // 3))
    action_order.extend(["idle"] * num_idles)
    rng.shuffle(action_order)

    session_duration = rng.randint(dur_range[0], dur_range[1])

    return {
        "action_order": action_order,
        "likes": counts.get("likes", 0),
        "views": counts.get("views", 0),
        "scrolls": counts.get("scrolls", 0),
        "session_duration_target_minutes": session_duration,
    }


async def create_daily_warmup_plan(account_id: str) -> None:
    """Create all warmup jobs for today for the given account."""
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

        # BUG FIX: Check idempotency in the ACCOUNT'S timezone, not UTC.
        # "Today" for the account depends on their timezone.
        tz = ZoneInfo(account.timezone)
        account_now = datetime.now(tz)
        account_today_start = account_now.replace(
            hour=0, minute=0, second=0, microsecond=0
        ).astimezone(timezone.utc)
        account_today_end = account_today_start + timedelta(days=1)

        existing = await db.execute(
            select(WarmupJob).where(
                WarmupJob.account_id == uid,
                WarmupJob.scheduled_at >= account_today_start,
                WarmupJob.scheduled_at < account_today_end,
            )
        )
        if existing.scalars().first() is not None:
            logger.info("Account %s already has jobs for today (%s), skipping",
                        account_id, account.timezone)
            return

        # Per-profile seeded RNG for today (in account's timezone)
        today_str = account_now.date().isoformat()
        daily_seed = hashlib.sha256(
            f"{account.persona_seed}:{today_str}".encode()
        ).hexdigest()
        rng = random.Random(int(daily_seed, 16))

        # Check skip day
        is_weekend = account_now.weekday() >= 5
        skip_prob = 0.65 if is_weekend else 0.15
        if rng.random() < skip_prob:
            job = WarmupJob(
                account_id=uid,
                status="skipped",
                scheduled_at=datetime.now(timezone.utc),
            )
            db.add(job)
            await db.commit()
            logger.info("Account %s skipping today (prob=%.2f)", account_id, skip_prob)
            return

        week = account.warmup_week
        if week == 1:
            num_sessions = rng.choice([1, 1, 2])
        elif week == 2:
            num_sessions = rng.choice([2, 2, 3])
        elif week == 3:
            num_sessions = rng.choice([2, 3, 3])
        else:
            num_sessions = rng.choice([2, 3, 3, 4])

        window_hours = account.active_window_end - account.active_window_start
        if window_hours <= 0:
            window_hours = 8

        for i in range(num_sessions):
            session_seed = hashlib.sha256(
                f"{daily_seed}:session:{i}".encode()
            ).hexdigest()
            session_rng = random.Random(int(session_seed, 16))

            center_fraction = (i + 0.5) / num_sessions
            center_hour = account.active_window_start + center_fraction * window_hours
            offset_minutes = session_rng.gauss(0, 20)

            scheduled_hour = center_hour + offset_minutes / 60
            scheduled_hour = max(
                account.active_window_start,
                min(account.active_window_end - 0.5, scheduled_hour),
            )

            hour_part = int(scheduled_hour)
            minute_part = int((scheduled_hour % 1) * 60)
            second_part = session_rng.randint(0, 59)

            scheduled_time = account_now.replace(
                hour=hour_part,
                minute=minute_part,
                second=second_part,
                microsecond=0,
            )

            planned = plan_session_actions(week, session_rng)

            job = WarmupJob(
                account_id=uid,
                status="pending",
                scheduled_at=scheduled_time.astimezone(timezone.utc),
                planned_actions=planned,
            )
            db.add(job)

        await db.commit()
        logger.info(
            "Created %d warmup sessions for account %s (week %d, tz=%s)",
            num_sessions, account_id, week, account.timezone,
        )


# ── Dispatch lock to prevent concurrent dispatch ─────────────────
_dispatch_lock = asyncio.Lock()


async def dispatch_pending_jobs() -> None:
    """Check for pending jobs that are due and dispatch to worker.

    Uses SELECT ... FOR UPDATE SKIP LOCKED to prevent race conditions
    when multiple scheduler ticks overlap.
    """
    from app.api.worker_ws import worker_manager

    if not worker_manager.is_online:
        return
    if worker_manager.is_busy:
        return

    # Only one dispatch at a time
    if _dispatch_lock.locked():
        return

    async with _dispatch_lock:
        now = datetime.now(timezone.utc)

        async with AsyncSessionLocal() as db:
            # BUG FIX: Use FOR UPDATE SKIP LOCKED to prevent race conditions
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
                logger.info("Skipped job %s -- account not active", job.id)
                return

            # BUG FIX: Mark as dispatched BEFORE sending to worker.
            # If the send fails, we'll revert. This prevents double-dispatch.
            job.status = "dispatched"
            job.dispatched_at = now
            await db.flush()

            # Determine session index
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            earlier = await db.execute(
                select(func.count(WarmupJob.id)).where(
                    WarmupJob.account_id == job.account_id,
                    WarmupJob.scheduled_at >= today_start,
                    WarmupJob.scheduled_at < job.scheduled_at,
                    WarmupJob.status.in_(["dispatched", "running", "completed"]),
                )
            )
            session_index = earlier.scalar() or 0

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
                    "account_name": account.name,
                    "session_index": session_index,
                },
            }

            sent = await worker_manager.send_to_worker(payload)
            if sent:
                await db.commit()
                worker_manager.is_busy = True
                worker_manager.current_job_id = job.id
                logger.info("Dispatched job %s for account %s", job.id, account.name)
            else:
                # Revert — put job back to pending
                job.status = "pending"
                job.dispatched_at = None
                await db.commit()
                logger.warning("Failed to send job %s to worker, reverted to pending", job.id)


async def advance_warmup_weeks() -> None:
    """Auto-advance warmup_week for active accounts (weekly)."""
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
                account.id, account.name, account.warmup_week,
            )
        await db.commit()
        logger.info("Advanced warmup week for %d accounts", len(accounts))


def _days_to_cron(active_days: list[str]) -> str:
    day_map = {"mon": "mon", "tue": "tue", "wed": "wed", "thu": "thu",
               "fri": "fri", "sat": "sat", "sun": "sun"}
    parts = [day_map[d] for d in active_days if d in day_map]
    return ",".join(parts) if parts else "mon-fri"


def schedule_account(account: Account) -> None:
    if scheduler is None:
        return

    job_id = f"warmup_plan_{account.id}"
    tz = ZoneInfo(account.timezone)
    dow = _days_to_cron(account.active_days)

    trigger = CronTrigger(
        hour=account.active_window_start,
        minute=0,
        day_of_week=dow,
        timezone=tz,
        jitter=1800,
    )

    scheduler.add_job(
        create_daily_warmup_plan,
        trigger=trigger,
        args=[str(account.id)],
        id=job_id,
        replace_existing=True,
        name=f"Daily plan: {account.name}",
    )
    logger.info("Scheduled account %s (%s) -- dow=%s, hour=%d, tz=%s",
                account.id, account.name, dow, account.active_window_start,
                account.timezone)


def unschedule_account(account_id: UUID) -> None:
    if scheduler is None:
        return
    job_id = f"warmup_plan_{account_id}"
    try:
        scheduler.remove_job(job_id)
        logger.info("Unscheduled account %s", account_id)
    except Exception:
        pass


async def init_scheduler() -> None:
    global scheduler

    scheduler = AsyncIOScheduler(timezone="UTC")

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Account).where(Account.status == "active")
        )
        accounts = result.scalars().all()
        for account in accounts:
            schedule_account(account)
        logger.info("Loaded %d active accounts into scheduler", len(accounts))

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
        logger.info("Scheduler shut down")


def get_scheduled_jobs() -> list[dict[str, Any]]:
    if scheduler is None:
        return []
    jobs = scheduler.get_jobs()
    return [
        {
            "id": job.id,
            "name": job.name,
            "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
            "trigger": str(job.trigger),
        }
        for job in jobs
    ]


from app.services.scheduler_runtime import *  # noqa: F401,F403,E402
