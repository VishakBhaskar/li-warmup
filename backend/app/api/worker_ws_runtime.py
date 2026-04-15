import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.account import Account
from app.models.action_log import ActionLog
from app.models.job import WarmupJob
from app.models.notification import Notification
from app.schemas.job import extract_job_type
from app.services.account_safety import get_account_block_reason
from app.services.debug_artifacts import list_job_artifacts, save_job_artifact
from app.services.email import send_alert_email
from app.services.settings_service import get_effective_worker_secret, set_circuit_breaker

logger = logging.getLogger(__name__)

router = APIRouter(tags=["worker-ws"])

CHECKPOINT_COOLDOWN_HOURS = 8
QUARANTINE_FAILURE_THRESHOLD = 3
QUARANTINE_HOURS = 12
CIRCUIT_BREAKER_PAUSE_MINUTES = 45


class WorkerManager:
    """Singleton that tracks the worker WebSocket connection."""

    def __init__(self) -> None:
        self.worker_ws: WebSocket | None = None
        self.last_heartbeat: datetime | None = None
        self.is_busy: bool = False
        self.current_job_id: UUID | None = None
        self.mode: str | None = None
        self.mock_mode: bool = False
        self.debug_mode: bool = False
        self.artifact_capture_enabled: bool = False
        self.environment_label: str | None = None
        self._lock = asyncio.Lock()

    @property
    def is_online(self) -> bool:
        if self.worker_ws is None or self.last_heartbeat is None:
            return False
        elapsed = (datetime.now(timezone.utc) - self.last_heartbeat).total_seconds()
        return elapsed < 60

    async def send_to_worker(self, message: dict[str, Any]) -> bool:
        if self.worker_ws is None:
            return False
        try:
            await self.worker_ws.send_json(message)
            return True
        except Exception:
            return False

    def get_status(self) -> dict[str, Any]:
        return {
            "online": self.is_online,
            "is_busy": self.is_busy,
            "current_job_id": str(self.current_job_id) if self.current_job_id else None,
            "mode": self.mode,
            "mock_mode": self.mock_mode,
            "debug_mode": self.debug_mode,
            "artifact_capture_enabled": self.artifact_capture_enabled,
            "environment_label": self.environment_label,
        }


worker_manager = WorkerManager()


async def _broadcast_to_dashboard(message: dict[str, Any]) -> None:
    from app.api.dashboard_ws import dashboard_manager

    await dashboard_manager.broadcast(message)


async def _broadcast_worker_status() -> None:
    await _broadcast_to_dashboard({"type": "worker_status", **worker_manager.get_status()})


def _looks_like_checkpoint(detail: str) -> bool:
    text = detail.lower()
    return any(
        marker in text
        for marker in ("checkpoint", "challenge", "authwall", "security", "verify")
    )


def _humanize_label(value: str) -> str:
    return value.replace("_", " ").strip()


def _job_label(job_type: str) -> str:
    return "login check" if job_type == "login_check" else "warmup session"


def _coerce_bool(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _apply_worker_runtime_flags(data: dict[str, Any]) -> None:
    mode = data.get("mode")
    if isinstance(mode, str) and mode:
        worker_manager.mode = mode
    if "mock_mode" in data:
        worker_manager.mock_mode = bool(data.get("mock_mode"))
    if "debug_mode" in data:
        worker_manager.debug_mode = bool(data.get("debug_mode"))
    if "artifact_capture_enabled" in data:
        worker_manager.artifact_capture_enabled = bool(data.get("artifact_capture_enabled"))
    environment_label = data.get("environment_label")
    if isinstance(environment_label, str) and environment_label:
        worker_manager.environment_label = environment_label
    if worker_manager.mode is None:
        worker_manager.mode = "mock" if worker_manager.mock_mode else "normal"


def _normalize_worker_event(
    data: dict[str, Any],
    *,
    default_action_type: str,
    default_event_type: str,
    default_status: str,
    default_message: str,
    occurred_at: datetime,
) -> dict[str, Any]:
    detail = data.get("detail")
    detail_dict = detail if isinstance(detail, dict) else {}

    action_type = data.get("action_type")
    if not isinstance(action_type, str) or not action_type:
        action_type = data.get("action")
    if not isinstance(action_type, str) or not action_type:
        action_type = detail_dict.get("action_type")
    if not isinstance(action_type, str) or not action_type:
        action_type = default_action_type

    event_type = data.get("event_type")
    if not isinstance(event_type, str) or not event_type:
        event_type = detail_dict.get("event_type")
    if not isinstance(event_type, str) or not event_type:
        event_type = default_event_type

    status = data.get("status")
    if not isinstance(status, str) or not status:
        status = detail_dict.get("status")
    if not isinstance(status, str) or not status:
        status = default_status

    message = data.get("message")
    if not isinstance(message, str) or not message:
        message = detail_dict.get("message")
    if not isinstance(message, str) or not message:
        message = default_message

    timestamp = data.get("timestamp")
    if not isinstance(timestamp, str) or not timestamp:
        raw_timestamp = detail_dict.get("timestamp")
        if isinstance(raw_timestamp, str) and raw_timestamp:
            timestamp = raw_timestamp
        else:
            timestamp = occurred_at.isoformat()

    duration_ms: int | None = None
    raw_duration = data.get("duration_ms", detail_dict.get("duration_ms"))
    if raw_duration is not None:
        try:
            duration_ms = int(raw_duration)
        except (TypeError, ValueError):
            duration_ms = None

    normalized_detail = {
        **detail_dict,
        "event_type": event_type,
        "action_type": action_type,
        "status": status,
        "message": message,
        "timestamp": timestamp,
    }
    artifact = data.get("artifact")
    if isinstance(artifact, dict):
        normalized_detail["artifact"] = artifact
    error = data.get("error")
    if isinstance(error, str) and error:
        normalized_detail["error"] = error
    job_type = data.get("job_type")
    if isinstance(job_type, str) and job_type:
        normalized_detail["job_type"] = job_type
    if duration_ms is not None:
        normalized_detail["duration_ms"] = duration_ms

    for key in ("session_id", "mode", "environment_label"):
        value = data.get(key, detail_dict.get(key))
        if isinstance(value, str) and value:
            normalized_detail[key] = value

    for key in ("mock_mode", "debug_mode", "artifact_capture_enabled"):
        value = _coerce_bool(data.get(key, detail_dict.get(key)))
        if value is not None:
            normalized_detail[key] = value

    return {
        "action_type": action_type,
        "event_type": event_type,
        "status": status,
        "message": message,
        "timestamp": timestamp,
        "duration_ms": duration_ms,
        "detail": normalized_detail,
    }


def _normalize_progress_event(
    data: dict[str, Any],
    occurred_at: datetime,
) -> dict[str, Any]:
    action_type = data.get("action_type")
    if not isinstance(action_type, str) or not action_type:
        action_type = data.get("action", "unknown")
    detail = data.get("detail")
    detail_dict = detail if isinstance(detail, dict) else {}

    raw_event_type = detail_dict.get("event_type")
    event_type = raw_event_type if isinstance(raw_event_type, str) and raw_event_type else None
    if event_type is None:
        if action_type == "scroll":
            event_type = "scroll_block_finish"
        elif action_type == "like":
            event_type = "like_success"
        elif action_type == "view_profile":
            event_type = "profile_view_finish"
        elif action_type == "idle":
            event_type = "idle"
        else:
            event_type = action_type

    raw_status = detail_dict.get("status")
    status = raw_status if isinstance(raw_status, str) and raw_status else None
    if status is None:
        if event_type.endswith("_start"):
            status = "started"
        elif event_type.endswith("_skip"):
            status = "skipped"
        elif event_type.endswith("_failure"):
            status = "failed"
        elif event_type.endswith("_success"):
            status = "success"
        elif event_type.endswith("_finish"):
            status = "completed"
        else:
            status = "info"

    raw_message = detail_dict.get("message")
    message = raw_message if isinstance(raw_message, str) and raw_message else None
    if message is None:
        if event_type == "scroll_block_finish":
            message = (
                f"Finished scroll block {detail_dict.get('pass', '?')} of {detail_dict.get('total', '?')}"
            )
        elif event_type == "like_success":
            message = f"Liked post {detail_dict.get('liked', '?')} of {detail_dict.get('target', '?')}"
        elif event_type == "profile_view_finish":
            message = (
                f"Viewed profile {detail_dict.get('viewed', '?')} of {detail_dict.get('target', '?')}"
            )
        elif event_type == "idle":
            message = "Reading feed"
        else:
            message = _humanize_label(event_type).capitalize()

    return _normalize_worker_event(
        data,
        default_action_type=action_type,
        default_event_type=event_type,
        default_status=status,
        default_message=message,
        occurred_at=occurred_at,
    )


async def _broadcast_notification(
    notification: Notification,
    account_name: str | None = None,
) -> None:
    await _broadcast_to_dashboard(
        {
            "type": "notification",
            "id": str(notification.id),
            "notification_type": notification.type,
            "message": notification.message,
            "account_id": str(notification.account_id) if notification.account_id else None,
            "account_name": account_name,
            "timestamp": notification.created_at.isoformat() if notification.created_at else None,
        }
    )


async def _maybe_quarantine_account(
    account: Account,
    error: str,
    now: datetime,
) -> tuple[bool, str | None]:
    account.consecutive_failures = (account.consecutive_failures or 0) + 1
    if account.consecutive_failures < QUARANTINE_FAILURE_THRESHOLD:
        return False, None

    account.status = "paused"
    account.quarantined_until = now + timedelta(hours=QUARANTINE_HOURS)
    if _looks_like_checkpoint(error):
        account.cooldown_until = now + timedelta(hours=CHECKPOINT_COOLDOWN_HOURS)
        account.last_checkpoint_at = now
        return True, "checkpoint failures triggered quarantine"
    return True, "repeated failures triggered quarantine"


def _event_runtime_fields(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": event["detail"].get("session_id"),
        "mode": event["detail"].get("mode"),
        "mock_mode": event["detail"].get("mock_mode"),
        "debug_mode": event["detail"].get("debug_mode"),
        "artifact_capture_enabled": event["detail"].get("artifact_capture_enabled"),
        "environment_label": event["detail"].get("environment_label"),
    }


async def _handle_heartbeat(data: dict[str, Any]) -> None:
    worker_manager.last_heartbeat = datetime.now(timezone.utc)
    worker_manager.is_busy = data.get("is_busy", False)
    job_id = data.get("current_job_id")
    worker_manager.current_job_id = UUID(job_id) if job_id else None
    _apply_worker_runtime_flags(data)
    await worker_manager.send_to_worker({"type": "heartbeat_ack"})
    await _broadcast_worker_status()


async def _handle_job_started(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    now = datetime.now(timezone.utc)
    _apply_worker_runtime_flags(data)
    job_type_from_payload = data.get("job_type")

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        account_name = None
        account_id = None
        job_type = (
            str(job_type_from_payload)
            if isinstance(job_type_from_payload, str) and job_type_from_payload
            else "warmup_session"
        )
        if job:
            job.status = "running"
            job.started_at = now
            account_id = job.account_id
            job_type = extract_job_type(job.planned_actions)
            event = _normalize_worker_event(
                data,
                default_action_type="session",
                default_event_type="session_start",
                default_status="started",
                default_message=f"{_job_label(job_type).capitalize()} started",
                occurred_at=now,
            )
            if job.account_id:
                account = await db.get(Account, job.account_id)
                account_name = account.name if account else None
            db.add(
                ActionLog(
                    job_id=job_id,
                    account_id=job.account_id,
                    action_type=event["action_type"],
                    detail=event["detail"],
                    duration_ms=event["duration_ms"],
                )
            )
            await db.commit()

            await _broadcast_to_dashboard(
                {
                    "type": "job_update",
                    "job_id": str(job_id),
                    "status": "running",
                    "job_type": job_type,
                    "account_name": account_name,
                    "account_id": str(job.account_id),
                    "started_at": now.isoformat(),
                    "event_type": event["event_type"],
                    "message": event["message"],
                    "timestamp": event["timestamp"],
                    **_event_runtime_fields(event),
                }
            )

    worker_manager.is_busy = True
    worker_manager.current_job_id = job_id
    await _broadcast_worker_status()


async def _handle_job_progress(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    occurred_at = datetime.now(timezone.utc)
    _apply_worker_runtime_flags(data)
    progress_event = _normalize_progress_event(data, occurred_at)
    action_type = progress_event["action_type"]

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        account_name = None
        if job:
            if job.account_id:
                account = await db.get(Account, job.account_id)
                account_name = account.name if account else None
            db.add(
                ActionLog(
                    job_id=job_id,
                    account_id=job.account_id,
                    action_type=action_type,
                    detail=progress_event["detail"],
                    duration_ms=progress_event["duration_ms"],
                )
            )
            await db.commit()

    await _broadcast_to_dashboard(
        {
            "type": "job_progress",
            "job_id": str(job_id),
            "action": action_type,
            "action_type": progress_event["action_type"],
            "event_type": progress_event["event_type"],
            "status": progress_event["status"],
            "message": progress_event["message"],
            "timestamp": progress_event["timestamp"],
            "duration_ms": progress_event["duration_ms"],
            "detail": progress_event["detail"],
            "account_name": account_name,
            "account_id": str(job.account_id) if job else None,
            **_event_runtime_fields(progress_event),
        }
    )


async def _handle_job_artifact(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    occurred_at = datetime.now(timezone.utc)
    _apply_worker_runtime_flags(data)
    artifact_event = _normalize_worker_event(
        data,
        default_action_type=str(data.get("action_type") or "session"),
        default_event_type="debug_artifact",
        default_status="captured",
        default_message=str(data.get("message") or "Captured debug artifact"),
        occurred_at=occurred_at,
    )

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        if not job:
            return

        account_name = None
        if job.account_id:
            account = await db.get(Account, job.account_id)
            account_name = account.name if account else None

        action_log_result = await db.execute(
            select(ActionLog)
            .where(ActionLog.job_id == job_id)
            .order_by(ActionLog.executed_at.asc())
        )
        action_logs = action_log_result.scalars().all()
        artifact_metadata = save_job_artifact(
            job.id,
            artifact_event["detail"],
            existing_count=len(list_job_artifacts(job.id, action_logs)),
        )
        if artifact_metadata is None:
            logger.info("Skipped debug artifact for job %s due to bounds or invalid payload", job_id)
            return

        artifact_event["detail"] = {
            **artifact_event["detail"],
            "artifact": artifact_metadata,
        }
        db.add(
            ActionLog(
                job_id=job_id,
                account_id=job.account_id,
                action_type=artifact_event["action_type"],
                detail=artifact_event["detail"],
                duration_ms=artifact_event["duration_ms"],
            )
        )
        await db.commit()

    await _broadcast_to_dashboard(
        {
            "type": "job_progress",
            "job_id": str(job_id),
            "action": artifact_event["action_type"],
            "action_type": artifact_event["action_type"],
            "event_type": artifact_event["event_type"],
            "status": artifact_event["status"],
            "message": artifact_event["message"],
            "timestamp": artifact_event["timestamp"],
            "duration_ms": artifact_event["duration_ms"],
            "detail": artifact_event["detail"],
            "account_name": account_name,
            "account_id": str(job.account_id),
            **_event_runtime_fields(artifact_event),
        }
    )


async def _handle_job_completed(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    result = data.get("result", {})
    now = datetime.now(timezone.utc)
    _apply_worker_runtime_flags(data)

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        account_name = None
        account_id = None
        job_type = "warmup_session"
        if job:
            job.status = "completed"
            job.completed_at = now
            job.executed_actions = result
            account_id = job.account_id
            job_type = extract_job_type(job.planned_actions)
            event = _normalize_worker_event(
                data,
                default_action_type="session",
                default_event_type="session_completed",
                default_status="completed",
                default_message=f"{_job_label(job_type).capitalize()} completed",
                occurred_at=now,
            )
            if job.account_id:
                account = await db.get(Account, job.account_id)
                if account:
                    account.consecutive_failures = 0
                    if not get_account_block_reason(account, now) and account.status == "paused":
                        account.status = "active"
                account_name = account.name if account else None
            db.add(
                ActionLog(
                    job_id=job_id,
                    account_id=job.account_id,
                    action_type=event["action_type"],
                    detail=event["detail"],
                    duration_ms=event["duration_ms"],
                )
            )
            await db.commit()

            await _broadcast_to_dashboard(
                {
                    "type": "job_update",
                    "job_id": str(job_id),
                    "status": "completed",
                    "job_type": job_type,
                    "account_name": account_name,
                    "account_id": str(job.account_id),
                    "completed_at": now.isoformat(),
                    "event_type": event["event_type"],
                    "message": event["message"],
                    "timestamp": event["timestamp"],
                    **_event_runtime_fields(event),
                }
            )

    worker_manager.is_busy = False
    worker_manager.current_job_id = None
    await _broadcast_worker_status()


async def _handle_job_failed(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    error = data.get("error", "Unknown error")
    now = datetime.now(timezone.utc)
    _apply_worker_runtime_flags(data)

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        account_name = None
        account_id = None
        account: Account | None = None
        notification: Notification | None = None
        job_type = "warmup_session"

        if job:
            job.status = "failed"
            job.completed_at = now
            job.error = error
            account_id = job.account_id
            job_type = extract_job_type(job.planned_actions)
            event = _normalize_worker_event(
                data,
                default_action_type="session",
                default_event_type="session_failed",
                default_status="failed",
                default_message=f"{_job_label(job_type).capitalize()} failed: {error}",
                occurred_at=now,
            )
            if job.account_id:
                account = await db.get(Account, job.account_id)
                account_name = account.name if account else None
                if account:
                    quarantined, reason = await _maybe_quarantine_account(account, error, now)
                    if quarantined:
                        notification = Notification(
                            account_id=account_id,
                            type="account_quarantined",
                            message=(
                                f"Account '{account.name}' was quarantined until "
                                f"{account.quarantined_until.isoformat()} because {reason}."
                            ),
                        )
                        db.add(notification)
                        await set_circuit_breaker(
                            db,
                            pause_until=now + timedelta(minutes=CIRCUIT_BREAKER_PAUSE_MINUTES),
                            reason=reason or "repeated failures",
                        )

            failure_notification = Notification(
                account_id=account_id,
                type="job_failed",
                message=f"Job failed for {account_name or 'unknown'}: {error}",
            )
            db.add(failure_notification)
            db.add(
                ActionLog(
                    job_id=job_id,
                    account_id=job.account_id,
                    action_type=event["action_type"],
                    detail=event["detail"],
                    duration_ms=event["duration_ms"],
                )
            )
            await db.commit()

            await _broadcast_to_dashboard(
                {
                    "type": "job_update",
                    "job_id": str(job_id),
                    "status": "failed",
                    "job_type": job_type,
                    "account_name": account_name,
                    "account_id": str(account_id) if account_id else None,
                    "error": error,
                    "event_type": event["event_type"],
                    "message": event["message"],
                    "timestamp": event["timestamp"],
                    **_event_runtime_fields(event),
                }
            )
            await _broadcast_notification(failure_notification, account_name=account_name)
            if notification is not None:
                await _broadcast_notification(notification, account_name=account_name)

    worker_manager.is_busy = False
    worker_manager.current_job_id = None
    await _broadcast_worker_status()


async def _handle_account_logged_out(data: dict[str, Any]) -> None:
    account_id = UUID(data["account_id"])
    detail = data.get("detail", "")
    now = datetime.now(timezone.utc)
    _apply_worker_runtime_flags(data)
    event = _normalize_worker_event(
        data,
        default_action_type="session",
        default_event_type=str(data.get("event_type") or "logged_out_detected"),
        default_status="failed",
        default_message=str(detail or "Account appears to be logged out"),
        occurred_at=now,
    )
    raw_job_id = data.get("job_id")
    job_id: UUID | None = None
    if raw_job_id:
        try:
            job_id = UUID(str(raw_job_id))
        except ValueError:
            job_id = None

    async with AsyncSessionLocal() as db:
        account = await db.get(Account, account_id)
        notification: Notification | None = None
        account_name: str | None = None
        job = await db.get(WarmupJob, job_id) if job_id is not None else None
        if account:
            account_name = account.name
            account.status = "logged_out"
            account.cooldown_until = now + timedelta(hours=CHECKPOINT_COOLDOWN_HOURS)
            account.last_checkpoint_at = now
            account.consecutive_failures = max(1, account.consecutive_failures or 0)

            notification = Notification(
                account_id=account_id,
                type="logged_out",
                message=f"Account '{account.name}' was logged out: {detail}",
            )
            db.add(notification)

            if _looks_like_checkpoint(detail):
                await set_circuit_breaker(
                    db,
                    pause_until=now + timedelta(minutes=CIRCUIT_BREAKER_PAUSE_MINUTES),
                    reason=f"Checkpoint detected for {account.name}",
                )

            if job is not None:
                db.add(
                    ActionLog(
                        job_id=job.id,
                        account_id=account_id,
                        action_type=event["action_type"],
                        detail=event["detail"],
                        duration_ms=event["duration_ms"],
                    )
                )

            await db.commit()
            await _broadcast_notification(notification, account_name=account.name)
            if job is not None:
                await _broadcast_to_dashboard(
                    {
                        "type": "job_progress",
                        "job_id": str(job.id),
                        "action": event["action_type"],
                        "action_type": event["action_type"],
                        "event_type": event["event_type"],
                        "status": event["status"],
                        "message": event["message"],
                        "timestamp": event["timestamp"],
                        "duration_ms": event["duration_ms"],
                        "detail": event["detail"],
                        "account_name": account_name,
                        "account_id": str(account_id),
                        **_event_runtime_fields(event),
                    }
                )

            asyncio.create_task(
                send_alert_email(
                    f"LinkedIn Warmup Alert: {account.name} logged out",
                    (
                        f"Account '{account.name}' was logged out.\n\nDetail: {detail}\n\n"
                        "Please check the dashboard."
                    ),
                )
            )


async def _handle_account_login_ok(data: dict[str, Any]) -> None:
    account_id = UUID(data["account_id"])
    now = datetime.now(timezone.utc)
    _apply_worker_runtime_flags(data)
    event = _normalize_worker_event(
        data,
        default_action_type="session",
        default_event_type="login_verified",
        default_status="success",
        default_message="Account login verified",
        occurred_at=now,
    )
    raw_job_id = data.get("job_id")
    job_id: UUID | None = None
    if raw_job_id:
        try:
            job_id = UUID(str(raw_job_id))
        except ValueError:
            job_id = None

    async with AsyncSessionLocal() as db:
        account = await db.get(Account, account_id)
        job = await db.get(WarmupJob, job_id) if job_id is not None else None
        if account:
            account.consecutive_failures = 0
            if account.cooldown_until and account.cooldown_until <= now:
                account.cooldown_until = None
            if account.quarantined_until and account.quarantined_until <= now:
                account.quarantined_until = None
            if account.status == "logged_out" and not get_account_block_reason(account, now):
                account.status = "active"
            if job is not None:
                db.add(
                    ActionLog(
                        job_id=job.id,
                        account_id=account_id,
                        action_type=event["action_type"],
                        detail=event["detail"],
                        duration_ms=event["duration_ms"],
                    )
                )
            await db.commit()
            if job is not None:
                await _broadcast_to_dashboard(
                    {
                        "type": "job_progress",
                        "job_id": str(job.id),
                        "action": event["action_type"],
                        "action_type": event["action_type"],
                        "event_type": event["event_type"],
                        "status": event["status"],
                        "message": event["message"],
                        "timestamp": event["timestamp"],
                        "duration_ms": event["duration_ms"],
                        "detail": event["detail"],
                        "account_name": account.name,
                        "account_id": str(account_id),
                        **_event_runtime_fields(event),
                    }
                )


async def _handle_disconnect(was_online: bool) -> None:
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(WarmupJob).where(WarmupJob.status.in_(["running", "dispatched"]))
        )
        stale_jobs = result.scalars().all()
        for job in stale_jobs:
            job.status = "failed"
            job.completed_at = now
            job.error = "Worker disconnected"

        notification: Notification | None = None
        if was_online:
            notification = Notification(
                type="worker_offline",
                message="Worker went offline unexpectedly",
            )
            db.add(notification)

        await db.commit()

        if notification is not None:
            await _broadcast_notification(notification)
            asyncio.create_task(
                send_alert_email(
                    "LinkedIn Warmup Alert: Worker offline",
                    "The warmup worker went offline unexpectedly.\n\nPlease check the dashboard.",
                )
            )

    await _broadcast_worker_status()


MESSAGE_HANDLERS = {
    "heartbeat": _handle_heartbeat,
    "job_started": _handle_job_started,
    "job_progress": _handle_job_progress,
    "job_artifact": _handle_job_artifact,
    "job_completed": _handle_job_completed,
    "job_failed": _handle_job_failed,
    "account_logged_out": _handle_account_logged_out,
    "account_login_ok": _handle_account_login_ok,
}


@router.websocket("/ws/worker")
async def worker_websocket(
    ws: WebSocket,
    token: str = Query(...),
) -> None:
    async with AsyncSessionLocal() as db:
        effective_token = await get_effective_worker_secret(db)
    if token != effective_token:
        await ws.close(code=4001, reason="Invalid token")
        return

    await ws.accept()

    async with worker_manager._lock:
        if worker_manager.worker_ws is not None:
            try:
                await worker_manager.worker_ws.close(code=4002, reason="Replaced by new worker")
            except Exception:
                pass
        worker_manager.worker_ws = ws
        worker_manager.last_heartbeat = datetime.now(timezone.utc)
        worker_manager.is_busy = False
        worker_manager.current_job_id = None
        worker_manager.mode = None
        worker_manager.mock_mode = False
        worker_manager.debug_mode = False
        worker_manager.artifact_capture_enabled = False
        worker_manager.environment_label = None

    logger.info("Worker connected")
    await _broadcast_worker_status()

    try:
        while True:
            data = await ws.receive_json()
            msg_type = data.get("type")
            handler = MESSAGE_HANDLERS.get(msg_type)
            if handler is None:
                logger.warning("Unknown worker message type: %s", msg_type)
                continue
            try:
                await handler(data)
            except Exception:
                logger.exception("Error handling worker message type=%s", msg_type)
    except WebSocketDisconnect:
        logger.info("Worker disconnected")
    except Exception:
        logger.exception("Worker WS error")
    finally:
        was_online = False
        async with worker_manager._lock:
            if worker_manager.worker_ws is ws:
                was_online = worker_manager.last_heartbeat is not None
                worker_manager.worker_ws = None
                worker_manager.is_busy = False
                worker_manager.current_job_id = None
                worker_manager.mode = None
                worker_manager.mock_mode = False
                worker_manager.debug_mode = False
                worker_manager.artifact_capture_enabled = False
                worker_manager.environment_label = None
        await _handle_disconnect(was_online)


__all__ = [
    "MESSAGE_HANDLERS",
    "WorkerManager",
    "router",
    "worker_manager",
    "worker_websocket",
]
