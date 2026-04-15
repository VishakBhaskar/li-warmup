import asyncio
import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from jose import JWTError

from app.database import AsyncSessionLocal
from app.models.user import User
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


async def _authenticate_dashboard_token(token: str) -> User | None:
    try:
        payload = decode_token(token)
        user_id = payload.get("sub")
        if not user_id:
            return None
    except (JWTError, Exception):
        return None

    try:
        user_uuid = UUID(str(user_id))
    except ValueError:
        return None

    async with AsyncSessionLocal() as db:
        user = await db.get(User, user_uuid)
        if user is None or not user.is_active:
            return None
        return user


@router.websocket("/ws/dashboard")
async def dashboard_websocket(ws: WebSocket, token: str = Query(...)) -> None:
    user = await _authenticate_dashboard_token(token)
    if user is None:
        await ws.close(code=4001, reason="Invalid token")
        return

    await dashboard_manager.connect(ws)

    from app.api.worker_ws import worker_manager

    await ws.send_json({"type": "worker_status", **worker_manager.get_status()})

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


__all__ = ["DashboardManager", "dashboard_manager", "router", "dashboard_websocket"]
