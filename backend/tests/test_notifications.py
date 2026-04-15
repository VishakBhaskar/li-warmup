import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification

pytestmark = pytest.mark.asyncio


async def test_list_notifications_empty(client: AsyncClient):
    resp = await client.get("/api/notifications")
    assert resp.status_code == 200
    assert resp.json() == []


async def test_mark_notification_read(client: AsyncClient, db: AsyncSession):
    n = Notification(type="job_failed", message="Test failure", read=False)
    db.add(n)
    await db.commit()
    await db.refresh(n)

    resp = await client.put(f"/api/notifications/{n.id}/read")
    assert resp.status_code == 200
    assert resp.json()["read"] is True


async def test_mark_all_read(client: AsyncClient, db: AsyncSession):
    for i in range(3):
        db.add(Notification(type="job_failed", message=f"Fail {i}", read=False))
    await db.commit()

    resp = await client.put("/api/notifications/read-all")
    assert resp.status_code == 200

    list_resp = await client.get("/api/notifications")
    assert all(n["read"] for n in list_resp.json())


async def test_unread_count(client: AsyncClient, db: AsyncSession):
    for i in range(3):
        db.add(Notification(type="job_failed", message=f"Unread {i}", read=False))
    for i in range(2):
        db.add(Notification(type="job_failed", message=f"Read {i}", read=True))
    await db.commit()

    resp = await client.get("/api/notifications/unread-count")
    assert resp.status_code == 200
    assert resp.json()["count"] == 3
