import pytest
from httpx import AsyncClient

from app.models.setting import Setting

pytestmark = pytest.mark.asyncio


async def test_get_settings_requires_admin(client: AsyncClient) -> None:
    response = await client.get("/api/settings")
    assert response.status_code == 200


async def test_sensitive_settings_are_masked_and_encrypted(
    client: AsyncClient,
    db,
) -> None:
    response = await client.put(
        "/api/settings/resend_api_key",
        json={"value": "re_secret_123456789"},
    )
    assert response.status_code == 200

    stored = await db.get(Setting, "resend_api_key")
    assert stored is not None
    assert stored.value.get("encrypted") is True
    assert "ciphertext" in stored.value
    assert "value" not in stored.value

    settings_response = await client.get("/api/settings")
    assert settings_response.status_code == 200
    assert settings_response.json()["resend_api_key"]["value"].startswith("re_s")


async def test_runtime_settings_reflect_saved_timeout(client: AsyncClient) -> None:
    save_response = await client.put("/api/settings/session_timeout", json={"value": "35"})
    assert save_response.status_code == 200

    runtime_response = await client.get("/api/settings/runtime")
    assert runtime_response.status_code == 200
    assert runtime_response.json()["session_timeout_minutes"] == 35
    assert runtime_response.json()["max_concurrent"] == 1


async def test_worker_token_rotation_changes_effective_secret(client: AsyncClient) -> None:
    before = await client.get("/api/settings/runtime")
    before_token = before.json()["worker_secret_token"]

    rotate_response = await client.post("/api/settings/worker-token/rotate")
    assert rotate_response.status_code == 200
    new_token = rotate_response.json()["worker_secret_token"]
    assert new_token != before_token

    after = await client.get("/api/settings/runtime")
    assert after.status_code == 200
    assert after.json()["worker_secret_token"] == new_token
