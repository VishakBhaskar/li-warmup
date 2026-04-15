import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio
pytest.skip("Replaced by websocket auth tests", allow_module_level=True)


async def test_worker_status_offline(client: AsyncClient):
    """When no worker is connected, status should be offline."""
    resp = await client.get("/api/worker/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["online"] is False
    assert data["is_busy"] is False
    assert data["current_job_id"] is None


async def test_worker_ws_rejects_invalid_token(client: AsyncClient):
    """WebSocket with wrong token should be rejected."""
    import websockets

    # The ASGI test client doesn't support WS easily, so we test via
    # the REST endpoint behavior. The WS auth is tested by verifying
    # that worker status stays offline when no valid WS connects.
    resp = await client.get("/api/worker/status")
    assert resp.json()["online"] is False
