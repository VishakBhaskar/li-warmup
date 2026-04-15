"""WebSocket client for communicating with the cloud backend."""
import asyncio
import base64
import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine

import websockets
from websockets.asyncio.client import ClientConnection

from worker.config import settings

logger = logging.getLogger(__name__)


class WorkerWSClient:
    """Manages the WebSocket connection to the cloud backend.

    Auto-reconnects with exponential backoff. Sends periodic heartbeats.
    Dispatches incoming job messages to a callback.
    """

    def __init__(
        self,
        cloud_ws_url: str,
        on_job_received: Callable[[dict[str, Any]], Coroutine[Any, Any, None]],
        heartbeat_interval: int = 20,
    ) -> None:
        self._url = cloud_ws_url
        self._on_job_received = on_job_received
        self._heartbeat_interval = heartbeat_interval

        self._ws: ClientConnection | None = None
        self._connected = asyncio.Event()
        self._running = True
        self._is_busy = False
        self._current_job_id: str | None = None
        self._job_context: dict[str, dict[str, Any]] = {}

        self._reconnect_delay = 1.0
        self._max_reconnect_delay = 30.0

    # ── Connection lifecycle ──────────────────────────────────────

    async def connect(self) -> None:
        """Connect to the cloud backend (blocks until stopped)."""
        while self._running:
            try:
                logger.info("Connecting to %s …", self._url)
                self._ws = await websockets.connect(
                    self._url,
                    ping_interval=30,
                    ping_timeout=10,
                    close_timeout=5,
                )
                self._connected.set()
                self._reconnect_delay = 1.0
                logger.info("WebSocket connected")
                await self.send_heartbeat()

                await self._receive_loop()

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("WebSocket error: %s", exc)

            # Disconnected — reset and wait before reconnecting
            self._connected.clear()
            self._ws = None

            if not self._running:
                break

            delay = self._reconnect_delay
            logger.info("Reconnecting in %.0fs …", delay)
            await asyncio.sleep(delay)
            self._reconnect_delay = min(
                self._reconnect_delay * 2, self._max_reconnect_delay
            )

    async def _receive_loop(self) -> None:
        """Read messages from the WebSocket until disconnection."""
        assert self._ws is not None
        try:
            async for raw in self._ws:
                if not self._running:
                    break
                try:
                    data = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    continue

                msg_type = data.get("type")

                if msg_type == "heartbeat_ack":
                    pass  # expected response
                elif msg_type == "job":
                    payload = data.get("payload", {})
                    logger.info(
                        "Received job %s for account %s",
                        payload.get("job_id", "?")[:8],
                        payload.get("account_id", "?")[:8],
                    )
                    # Run in a task so we keep reading WS messages
                    # (heartbeat_ack, cancel_job, etc.) while the job runs.
                    # The main.py _on_job_received callback uses a lock
                    # to ensure only one job executes at a time.
                    asyncio.create_task(self._on_job_received(payload))  # noqa: RUF006
                elif msg_type == "cancel_job":
                    job_id = data.get("job_id")
                    logger.info("Cancel requested for job %s", job_id)
                    # TODO: implement cancellation in Phase 6
                elif msg_type == "ping":
                    await self._send({"type": "pong"})
                else:
                    logger.debug("Unhandled message type: %s", msg_type)
        except websockets.ConnectionClosed:
            logger.info("WebSocket connection closed")

    async def close(self) -> None:
        """Gracefully close the connection."""
        self._running = False
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        self._connected.clear()

    # ── Sending helpers ───────────────────────────────────────────

    async def _send(self, message: dict[str, Any]) -> None:
        """Send a JSON message, silently dropping if not connected."""
        if self._ws is None:
            return
        try:
            await self._ws.send(json.dumps(message))
        except Exception as exc:
            logger.warning("Send failed: %s", exc)

    def _runtime_context(self) -> dict[str, Any]:
        debug_mode = settings.DEBUG_MODE or settings.LOG_LEVEL.upper() == "DEBUG"
        artifact_capture_enabled = debug_mode and settings.ENABLE_DEBUG_ARTIFACTS
        return {
            "mode": "mock" if settings.MOCK_MODE else "normal",
            "mock_mode": settings.MOCK_MODE,
            "debug_mode": debug_mode,
            "artifact_capture_enabled": artifact_capture_enabled,
            "environment_label": (
                settings.DEBUG_ARTIFACT_LABEL
                if artifact_capture_enabled
                else "Local Mock Worker"
                if settings.MOCK_MODE
                else "Worker"
            ),
        }

    def _iso_now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _store_job_context(
        self,
        job_id: str,
        *,
        account_id: str | None = None,
        session_id: str | None = None,
        job_type: str | None = None,
    ) -> None:
        existing = self._job_context.get(job_id, {})
        self._job_context[job_id] = {
            **existing,
            "account_id": account_id or existing.get("account_id"),
            "session_id": session_id or existing.get("session_id"),
            "job_type": job_type or existing.get("job_type"),
        }

    def _get_job_context(self, job_id: str) -> dict[str, Any]:
        return self._job_context.get(job_id, {})

    async def send_heartbeat(self) -> None:
        await self._send({
            "type": "heartbeat",
            "is_busy": self._is_busy,
            "current_job_id": self._current_job_id,
            **self._runtime_context(),
        })

    async def send_job_started(
        self,
        job_id: str,
        *,
        account_id: str | None = None,
        session_id: str | None = None,
        job_type: str | None = None,
        message: str | None = None,
    ) -> None:
        self._is_busy = True
        self._current_job_id = job_id
        self._store_job_context(
            job_id,
            account_id=account_id,
            session_id=session_id,
            job_type=job_type,
        )
        await self._send({
            "type": "job_started",
            "job_id": job_id,
            "account_id": account_id,
            "session_id": session_id,
            "job_type": job_type,
            "event_type": "session_start",
            "status": "started",
            "message": message or "Warmup session started",
            "timestamp": self._iso_now(),
            **self._runtime_context(),
        })

    async def send_job_progress(
        self, job_id: str, action: str, detail: dict[str, Any] | None = None
    ) -> None:
        context = self._get_job_context(job_id)
        payload = detail or {}
        await self._send({
            "type": "job_progress",
            "job_id": job_id,
            "account_id": context.get("account_id"),
            "session_id": payload.get("session_id", context.get("session_id")),
            "action": action,
            "action_type": payload.get("action_type", action),
            "event_type": payload.get("event_type"),
            "status": payload.get("status"),
            "message": payload.get("message"),
            "timestamp": payload.get("timestamp", self._iso_now()),
            "duration_ms": payload.get("duration_ms"),
            "detail": payload,
            **self._runtime_context(),
        })

    async def send_job_completed(
        self,
        job_id: str,
        result: dict[str, Any] | None = None,
        *,
        message: str | None = None,
    ) -> None:
        context = self._get_job_context(job_id)
        self._is_busy = False
        self._current_job_id = None
        await self._send({
            "type": "job_completed",
            "job_id": job_id,
            "account_id": context.get("account_id"),
            "session_id": context.get("session_id"),
            "job_type": context.get("job_type"),
            "event_type": "session_completed",
            "status": "completed",
            "message": message or "Warmup session completed",
            "timestamp": self._iso_now(),
            "result": result or {},
            **self._runtime_context(),
        })
        self._job_context.pop(job_id, None)

    async def send_job_failed(
        self,
        job_id: str,
        error: str,
        *,
        event_type: str = "session_failed",
        message: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        context = self._get_job_context(job_id)
        self._is_busy = False
        self._current_job_id = None
        await self._send({
            "type": "job_failed",
            "job_id": job_id,
            "account_id": context.get("account_id"),
            "session_id": context.get("session_id"),
            "job_type": context.get("job_type"),
            "event_type": event_type,
            "status": "failed",
            "message": message or error,
            "timestamp": self._iso_now(),
            "error": error,
            "detail": detail or {},
            **self._runtime_context(),
        })
        self._job_context.pop(job_id, None)

    async def send_account_logged_out(
        self,
        account_id: str,
        detail: str = "",
        *,
        job_id: str | None = None,
        session_id: str | None = None,
        event_type: str = "logged_out_detected",
    ) -> None:
        context = self._get_job_context(job_id) if job_id else {}
        await self._send({
            "type": "account_logged_out",
            "account_id": account_id,
            "job_id": job_id,
            "session_id": session_id or context.get("session_id"),
            "event_type": event_type,
            "status": "failed",
            "message": detail or "Account appears to be logged out",
            "timestamp": self._iso_now(),
            "detail": detail,
            **self._runtime_context(),
        })

    async def send_account_login_ok(
        self,
        account_id: str,
        *,
        job_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        context = self._get_job_context(job_id) if job_id else {}
        await self._send({
            "type": "account_login_ok",
            "account_id": account_id,
            "job_id": job_id,
            "session_id": session_id or context.get("session_id"),
            "event_type": "login_verified",
            "status": "success",
            "message": "Account login verified",
            "timestamp": self._iso_now(),
            **self._runtime_context(),
        })

    async def send_job_artifact(
        self,
        job_id: str,
        *,
        artifact_type: str,
        label: str,
        reason: str,
        content: bytes,
        content_type: str = "image/png",
        action_type: str = "session",
        session_id: str | None = None,
    ) -> None:
        context = self._get_job_context(job_id)
        await self._send({
            "type": "job_artifact",
            "job_id": job_id,
            "account_id": context.get("account_id"),
            "session_id": session_id or context.get("session_id"),
            "artifact": {
                "artifact_type": artifact_type,
                "label": label,
                "reason": reason,
                "content_type": content_type,
                "content_base64": base64.b64encode(content).decode(),
            },
            "action_type": action_type,
            "event_type": "debug_artifact",
            "status": "captured",
            "message": f"Captured {label}",
            "timestamp": self._iso_now(),
            **self._runtime_context(),
        })

    # ── Heartbeat loop ────────────────────────────────────────────

    async def heartbeat_loop(self) -> None:
        """Send heartbeats at a regular interval (run as a background task)."""
        while self._running:
            if self._connected.is_set():
                await self.send_heartbeat()
            await asyncio.sleep(self._heartbeat_interval)
