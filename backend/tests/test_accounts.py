import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def test_create_account(client: AsyncClient):
    resp = await client.post("/api/accounts", json={
        "name": "New Account",
        "email": "new@example.com",
        "multilogin_profile_id": "prof-001",
        "multilogin_folder_id": "fold-001",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "New Account"
    assert data["email"] == "new@example.com"
    assert data["persona_seed"] is not None
    assert len(data["persona_seed"]) == 64
    assert data["timezone"] == "UTC"
    assert data["active_window_start"] == 17
    assert data["active_window_end"] == 22
    assert data["active_days"] == ["mon", "tue", "wed", "thu", "fri"]
    assert data["daily_like_target_min"] == 0
    assert data["daily_like_target_max"] == 2
    assert data["persona_type"] == "casual_browser"
    assert data["warmup_week"] == 1
    assert data["status"] == "active"


async def test_create_account_with_timezone(client: AsyncClient):
    resp = await client.post("/api/accounts", json={
        "name": "NY Account",
        "email": "ny@example.com",
        "multilogin_profile_id": "prof-002",
        "multilogin_folder_id": "fold-002",
        "timezone": "America/New_York",
        "active_window_start": 10,
        "active_window_end": 18,
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["timezone"] == "America/New_York"
    assert data["active_window_start"] == 10
    assert data["active_window_end"] == 18


async def test_create_account_missing_required_fields(client: AsyncClient):
    resp = await client.post("/api/accounts", json={
        "email": "no-name@example.com",
        "multilogin_profile_id": "prof-003",
        "multilogin_folder_id": "fold-003",
    })
    assert resp.status_code == 422


async def test_create_account_rejects_invalid_like_range(client: AsyncClient):
    resp = await client.post("/api/accounts", json={
        "name": "Bad Range",
        "email": "bad-range@example.com",
        "multilogin_profile_id": "prof-004",
        "multilogin_folder_id": "fold-004",
        "daily_like_target_min": 4,
        "daily_like_target_max": 2,
    })
    assert resp.status_code == 422


async def test_update_account_rejects_negative_like_range(client: AsyncClient, sample_account: dict):
    resp = await client.put(
        f"/api/accounts/{sample_account['id']}",
        json={"daily_like_target_max": -1},
    )
    assert resp.status_code == 422


async def test_list_accounts(client: AsyncClient):
    for i in range(3):
        await client.post("/api/accounts", json={
            "name": f"Account {i}",
            "email": f"acct{i}@example.com",
            "multilogin_profile_id": f"prof-{i}",
            "multilogin_folder_id": f"fold-{i}",
        })
    resp = await client.get("/api/accounts")
    assert resp.status_code == 200
    assert len(resp.json()) == 3


async def test_get_account(client: AsyncClient, sample_account: dict):
    resp = await client.get(f"/api/accounts/{sample_account['id']}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "Test Account"


async def test_get_account_not_found(client: AsyncClient):
    resp = await client.get("/api/accounts/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404


async def test_update_account(client: AsyncClient, sample_account: dict):
    resp = await client.put(
        f"/api/accounts/{sample_account['id']}",
        json={"timezone": "Europe/London"},
    )
    assert resp.status_code == 200
    assert resp.json()["timezone"] == "Europe/London"


async def test_update_account_persists_daily_like_range(
    client: AsyncClient,
    sample_account: dict,
):
    resp = await client.put(
        f"/api/accounts/{sample_account['id']}",
        json={"daily_like_target_min": 1, "daily_like_target_max": 4},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["daily_like_target_min"] == 1
    assert data["daily_like_target_max"] == 4


async def test_update_account_status(client: AsyncClient, sample_account: dict):
    resp = await client.put(
        f"/api/accounts/{sample_account['id']}",
        json={"status": "paused"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "paused"


async def test_delete_account(client: AsyncClient, sample_account: dict):
    resp = await client.delete(f"/api/accounts/{sample_account['id']}")
    assert resp.status_code == 204

    resp = await client.get(f"/api/accounts/{sample_account['id']}")
    assert resp.status_code == 404


async def test_account_persona_seed_unique(client: AsyncClient):
    r1 = await client.post("/api/accounts", json={
        "name": "A1", "email": "a1@x.com",
        "multilogin_profile_id": "p1", "multilogin_folder_id": "f1",
    })
    r2 = await client.post("/api/accounts", json={
        "name": "A2", "email": "a2@x.com",
        "multilogin_profile_id": "p2", "multilogin_folder_id": "f2",
    })
    assert r1.json()["persona_seed"] != r2.json()["persona_seed"]
