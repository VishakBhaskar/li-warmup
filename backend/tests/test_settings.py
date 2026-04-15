import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio
pytest.skip("Replaced by security-focused settings tests", allow_module_level=True)


async def test_get_settings_default(client: AsyncClient):
    resp = await client.get("/api/settings")
    assert resp.status_code == 200
    assert isinstance(resp.json(), dict)


async def test_update_setting(client: AsyncClient):
    resp = await client.put("/api/settings/max_concurrent", json={"value": "2"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


async def test_get_specific_setting(client: AsyncClient):
    await client.put("/api/settings/session_timeout", json={"value": "45"})

    resp = await client.get("/api/settings")
    assert resp.status_code == 200
    settings = resp.json()
    assert "session_timeout" in settings
    assert settings["session_timeout"]["value"] == "45"
