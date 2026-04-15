import asyncio
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from jose import JWTError

from app.services.auth import decode_token

logger = logging.getLogger(__name__)

router = APIRouter(tags=["dashboard-ws"])


class DashboardManager:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)
        logger.info("Dashboard client connected (%d total)", len(self._clients))

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)
        logger.info("Dashboard client disconnected (%d total)", len(self._clients))

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self._clients)
        dead: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._clients.discard(ws)


dashboard_manager = DashboardManager()


@router.websocket("/ws/dashboard")
async def dashboard_websocket(ws: WebSocket, token: str = Query("")) -> None:
    # Validate JWT if provided (allow anonymous in dev if no token)
    if token:
        try:
            decode_token(token)
        except (JWTError, Exception):
            await ws.close(code=4001, reason="Invalid token")
            return

    await dashboard_manager.connect(ws)

    from app.api.worker_ws import worker_manager

    await ws.send_json({
        "type": "worker_status",
        "online": worker_manager.is_online,
        "is_busy": worker_manager.is_busy,
        "current_job_id": str(worker_manager.current_job_id)
        if worker_manager.current_job_id
        else None,
    })

    try:
        while True:
            try:
                data = await asyncio.wait_for(ws.receive_text(), timeout=30.0)
                if data == "ping":
                    await ws.send_json({"type": "pong"})
            except asyncio.TimeoutError:
                try:
                    await ws.send_json({"type": "ping"})
                except Exception:
                    break
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Dashboard WS error")
    finally:
        await dashboard_manager.disconnect(ws)


from app.api.dashboard_ws_runtime import *  # noqa: F401,F403,E402
