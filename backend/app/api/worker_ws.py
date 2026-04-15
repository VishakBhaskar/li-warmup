import asyncio
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from sqlalchemy import select, update

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.account import Account
from app.models.action_log import ActionLog
from app.models.job import WarmupJob
from app.models.notification import Notification
from app.services.email import send_alert_email

logger = logging.getLogger(__name__)

router = APIRouter(tags=["worker-ws"])


class WorkerManager:
    """Singleton that tracks the worker WebSocket connection."""

    def __init__(self) -> None:
        self.worker_ws: WebSocket | None = None
        self.last_heartbeat: datetime | None = None
        self.is_busy: bool = False
        self.current_job_id: UUID | None = None
        self._lock = asyncio.Lock()

    @property
    def is_online(self) -> bool:
        if self.worker_ws is None or self.last_heartbeat is None:
            return False
        elapsed = (datetime.now(timezone.utc) - self.last_heartbeat).total_seconds()
        return elapsed < 60

    async def send_to_worker(self, message: dict[str, Any]) -> bool:
        """Send a message to the worker. Returns True if sent."""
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
        }


worker_manager = WorkerManager()


async def _broadcast_to_dashboard(message: dict[str, Any]) -> None:
    from app.api.dashboard_ws import dashboard_manager
    await dashboard_manager.broadcast(message)


async def _broadcast_worker_status() -> None:
    await _broadcast_to_dashboard({
        "type": "worker_status",
        **worker_manager.get_status(),
    })


async def _handle_heartbeat(data: dict[str, Any]) -> None:
    worker_manager.last_heartbeat = datetime.now(timezone.utc)
    worker_manager.is_busy = data.get("is_busy", False)
    job_id = data.get("current_job_id")
    worker_manager.current_job_id = UUID(job_id) if job_id else None
    await worker_manager.send_to_worker({"type": "heartbeat_ack"})
    await _broadcast_worker_status()


async def _handle_job_started(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        if job:
            job.status = "running"
            job.started_at = now
            account_name = None
            if job.account_id:
                account = await db.get(Account, job.account_id)
                account_name = account.name if account else None
            await db.commit()

            await _broadcast_to_dashboard({
                "type": "job_update",
                "job_id": str(job_id),
                "status": "running",
                "account_name": account_name,
                "account_id": str(job.account_id),
                "started_at": now.isoformat(),
            })

    worker_manager.is_busy = True
    worker_manager.current_job_id = job_id


async def _handle_job_progress(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    action_type = data.get("action", "unknown")
    detail = data.get("detail", {})
    duration_ms = detail.get("duration_ms") if isinstance(detail, dict) else None

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        account_name = None
        if job:
            if job.account_id:
                account = await db.get(Account, job.account_id)
                account_name = account.name if account else None
            action_log = ActionLog(
                job_id=job_id,
                account_id=job.account_id,
                action_type=action_type,
                detail=detail,
                duration_ms=duration_ms,
            )
            db.add(action_log)
            await db.commit()

    account_id_str = str(job.account_id) if job else None
    await _broadcast_to_dashboard({
        "type": "job_progress",
        "job_id": str(job_id),
        "action": action_type,
        "detail": detail,
        "account_name": account_name,
        "account_id": account_id_str,
    })


async def _handle_job_completed(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    result = data.get("result", {})
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        if job:
            job.status = "completed"
            job.completed_at = now
            job.executed_actions = result
            account_name = None
            if job.account_id:
                account = await db.get(Account, job.account_id)
                account_name = account.name if account else None
            await db.commit()

            await _broadcast_to_dashboard({
                "type": "job_update",
                "job_id": str(job_id),
                "status": "completed",
                "account_name": account_name,
                "account_id": str(job.account_id),
                "completed_at": now.isoformat(),
            })

    worker_manager.is_busy = False
    worker_manager.current_job_id = None


async def _handle_job_failed(data: dict[str, Any]) -> None:
    job_id = UUID(data["job_id"])
    error = data.get("error", "Unknown error")
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as db:
        job = await db.get(WarmupJob, job_id)
        account_name = None
        account_id = None
        if job:
            job.status = "failed"
            job.completed_at = now
            job.error = error
            account_id = job.account_id
            if job.account_id:
                account = await db.get(Account, job.account_id)
                account_name = account.name if account else None
            notification = Notification(
                account_id=account_id,
                type="job_failed",
                message=f"Job failed for {account_name or 'unknown'}: {error}",
            )
            db.add(notification)
            await db.commit()

            await _broadcast_to_dashboard({
                "type": "job_update",
                "job_id": str(job_id),
                "status": "failed",
                "account_name": account_name,
                "account_id": str(account_id) if account_id else None,
                "error": error,
            })
            await _broadcast_to_dashboard({
                "type": "notification",
                "id": str(notification.id),
                "notification_type": "job_failed",
                "message": notification.message,
                "account_id": str(account_id) if account_id else None,
            })

    worker_manager.is_busy = False
    worker_manager.current_job_id = None


async def _handle_account_logged_out(data: dict[str, Any]) -> None:
    account_id = UUID(data["account_id"])
    detail = data.get("detail", "")

    async with AsyncSessionLocal() as db:
        account = await db.get(Account, account_id)
        account_name = None
        if account:
            account.status = "logged_out"
            account_name = account.name
            notification = Notification(
                account_id=account_id,
                type="logged_out",
                message=f"Account '{account_name}' was logged out: {detail}",
            )
            db.add(notification)
            await db.commit()

            await _broadcast_to_dashboard({
                "type": "notification",
                "id": str(notification.id),
                "notification_type": "logged_out",
                "message": notification.message,
                "account_id": str(account_id),
                "account_name": account_name,
            })

            asyncio.create_task(send_alert_email(
                f"LinkedIn Warmup Alert: {account_name} logged out",
                f"Account '{account_name}' was logged out.\n\nDetail: {detail}\n\nPlease check the dashboard.",
            ))


async def _handle_account_login_ok(data: dict[str, Any]) -> None:
    account_id = UUID(data["account_id"])

    async with AsyncSessionLocal() as db:
        account = await db.get(Account, account_id)
        if account and account.status == "logged_out":
            account.status = "active"
            await db.commit()


async def _handle_disconnect(was_online: bool) -> None:
    """Handle worker disconnect: fail running jobs, notify.

    Only creates a notification if the worker was previously online
    (avoids spurious notifications on startup or graceful reconnect).
    """
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as db:
        # Find all running/dispatched jobs and mark them failed
        result = await db.execute(
            select(WarmupJob).where(
                WarmupJob.status.in_(["running", "dispatched"])
            )
        )
        stale_jobs = result.scalars().all()
        for job in stale_jobs:
            job.status = "failed"
            job.completed_at = now
            job.error = "Worker disconnected"

        if was_online:
            notification = Notification(
                type="worker_offline",
                message="Worker went offline unexpectedly",
            )
            db.add(notification)

        await db.commit()

        if was_online:
            await _broadcast_to_dashboard({
                "type": "notification",
                "id": str(notification.id),
                "notification_type": "worker_offline",
                "message": notification.message,
                "account_id": None,
            })

            asyncio.create_task(send_alert_email(
                "LinkedIn Warmup Alert: Worker offline",
                "The warmup worker went offline unexpectedly.\n\nPlease check the dashboard.",
            ))

    await _broadcast_worker_status()


MESSAGE_HANDLERS = {
    "heartbeat": _handle_heartbeat,
    "job_started": _handle_job_started,
    "job_progress": _handle_job_progress,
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
    # Authenticate
    if token != settings.WORKER_SECRET_TOKEN:
        await ws.close(code=4001, reason="Invalid token")
        return

    await ws.accept()

    # Only one worker at a time
    async with worker_manager._lock:
        if worker_manager.worker_ws is not None:
            try:
                await worker_manager.worker_ws.close(
                    code=4002, reason="Replaced by new worker"
                )
            except Exception:
                pass
        worker_manager.worker_ws = ws
        worker_manager.last_heartbeat = datetime.now(timezone.utc)
        worker_manager.is_busy = False
        worker_manager.current_job_id = None

    logger.info("Worker connected")
    await _broadcast_worker_status()

    try:
        while True:
            data = await ws.receive_json()
            msg_type = data.get("type")
            handler = MESSAGE_HANDLERS.get(msg_type)
            if handler:
                try:
                    await handler(data)
                except Exception:
                    logger.exception("Error handling worker message type=%s", msg_type)
            else:
                logger.warning("Unknown worker message type: %s", msg_type)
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
        await _handle_disconnect(was_online)


from app.api.worker_ws_runtime import *  # noqa: F401,F403,E402
