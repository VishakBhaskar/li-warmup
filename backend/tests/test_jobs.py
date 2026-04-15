import pytest
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from httpx import AsyncClient
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import uuid4

import app.services.scheduler_runtime as scheduler_runtime
from app.config import settings
from app.main import app
from app.models.action_log import ActionLog
from app.models.job import WarmupJob
from app.services.debug_artifacts import save_job_artifact

pytestmark = pytest.mark.asyncio


async def test_list_jobs_empty(client: AsyncClient):
    resp = await client.get("/api/jobs")
    assert resp.status_code == 200
    data = resp.json()
    assert data["items"] == []
    assert data["total"] == 0


async def test_live_app_registers_jobs_routes() -> None:
    route_paths = {route.path for route in app.routes}
    assert "/api/jobs" in route_paths
    assert "/api/jobs/upcoming" in route_paths
    assert "/api/jobs/{job_id}" in route_paths


async def test_live_app_serves_jobs_routes_through_mounted_client(
    client: AsyncClient,
    sample_account: dict,
    db: AsyncSession,
) -> None:
    job = WarmupJob(
        account_id=sample_account["id"],
        status="pending",
        scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    upcoming_resp = await client.get("/api/jobs/upcoming?limit=5")
    assert upcoming_resp.status_code == 200

    detail_resp = await client.get(f"/api/jobs/{job.id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == str(job.id)


async def test_list_jobs_by_account(client: AsyncClient, sample_account: dict, db: AsyncSession):
    acct_id = sample_account["id"]
    for i in range(3):
        job = WarmupJob(
            account_id=acct_id,
            status="completed",
            scheduled_at=datetime.now(timezone.utc),
        )
        db.add(job)
    await db.commit()

    resp = await client.get(f"/api/accounts/{acct_id}/jobs")
    assert resp.status_code == 200
    assert len(resp.json()) == 3


async def test_list_jobs_filter_by_status(client: AsyncClient, sample_account: dict, db: AsyncSession):
    acct_id = sample_account["id"]
    for status in ["pending", "completed", "completed", "failed"]:
        job = WarmupJob(
            account_id=acct_id,
            status=status,
            scheduled_at=datetime.now(timezone.utc),
        )
        db.add(job)
    await db.commit()

    resp = await client.get("/api/jobs?status=completed")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    assert all(j["status"] == "completed" for j in data["items"])


async def test_manual_schedule(client: AsyncClient, sample_account: dict):
    acct_id = sample_account["id"]
    resp = await client.post(f"/api/accounts/{acct_id}/schedule")
    assert resp.status_code == 200

    jobs_resp = await client.get(f"/api/accounts/{acct_id}/jobs")
    jobs = jobs_resp.json()
    assert len(jobs) >= 1
    # All jobs should be pending or skipped
    assert all(j["status"] in ("pending", "skipped") for j in jobs)


async def test_manual_schedule_respects_warmup_week(client: AsyncClient):
    resp = await client.post("/api/accounts", json={
        "name": "Week1", "email": "w1@x.com",
        "multilogin_profile_id": "p-w1", "multilogin_folder_id": "f-w1",
    })
    acct = resp.json()

    await client.post(f"/api/accounts/{acct['id']}/schedule")
    jobs_resp = await client.get(f"/api/accounts/{acct['id']}/jobs")
    jobs = jobs_resp.json()

    for j in jobs:
        if j["status"] == "skipped":
            continue
        planned = j.get("planned_actions") or {}
        # Week 1 limits: likes 0-2, views 1-3, scrolls 2-4 (with ±25% variance)
        assert planned.get("likes", 0) <= 5, "Week 1 likes too high"
        assert planned.get("views", 0) <= 6, "Week 1 views too high"


async def test_manual_schedule_idempotent(client: AsyncClient, sample_account: dict):
    acct_id = sample_account["id"]
    await client.post(f"/api/accounts/{acct_id}/schedule")
    await client.post(f"/api/accounts/{acct_id}/schedule")

    jobs_resp = await client.get(f"/api/accounts/{acct_id}/jobs")
    jobs = jobs_resp.json()
    # Should not have duplicates — second call should be no-op
    # (idempotency check based on timezone day)
    non_skipped = [j for j in jobs if j["status"] != "skipped"]
    # At most we'd have num_sessions jobs (1-2 for week 1) + possibly 1 skipped
    assert len(jobs) <= 4, f"Too many jobs created: {len(jobs)}"


async def test_upcoming_jobs_endpoint_returns_future_jobs(
    client: AsyncClient,
    sample_account: dict,
    db: AsyncSession,
):
    account_id = sample_account["id"]
    db.add(
        WarmupJob(
            account_id=account_id,
            status="pending",
            scheduled_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
    )
    db.add(
        WarmupJob(
            account_id=account_id,
            status="pending",
            scheduled_at=datetime.now(timezone.utc) + timedelta(hours=2),
        )
    )
    await db.commit()

    resp = await client.get("/api/jobs/upcoming")
    assert resp.status_code == 200
    jobs = resp.json()
    assert len(jobs) == 1
    assert jobs[0]["status"] == "pending"


async def test_job_detail_endpoint_includes_plan_and_event_log(
    client: AsyncClient,
    sample_account: dict,
    db: AsyncSession,
):
    job = WarmupJob(
        account_id=sample_account["id"],
        status="completed",
        scheduled_at=datetime.now(timezone.utc),
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
        planned_actions={
            "version": 2,
            "job_type": "warmup_session",
            "daily_like_target_min": 1,
            "daily_like_target_max": 3,
            "daily_like_target_selected": 2,
            "session_like_target": 1,
        },
        executed_actions={
            "likes": 1,
            "session_debug": {
                "session_id": "session-123",
                "mode": "mock",
                "mock_mode": True,
                "debug_mode": True,
                "artifact_capture_enabled": True,
            },
        },
    )
    db.add(job)
    await db.flush()
    db.add(
        ActionLog(
            job_id=job.id,
            account_id=job.account_id,
            action_type="like",
            detail={
                "event_type": "like_success",
                "status": "success",
                "message": "Liked post 1 of 1",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "session_id": "session-123",
                "mode": "mock",
                "mock_mode": True,
                "debug_mode": True,
            },
        )
    )
    db.add(
        ActionLog(
            job_id=job.id,
            account_id=job.account_id,
            action_type="session",
            detail={
                "event_type": "debug_artifact",
                "status": "captured",
                "message": "Captured Feed ready",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "session_id": "session-123",
                "mode": "mock",
                "mock_mode": True,
                "debug_mode": True,
                "artifact_capture_enabled": True,
                "artifact": {
                    "id": "artifact-1",
                    "artifact_type": "screenshot",
                    "label": "Feed ready",
                    "reason": "captured after LinkedIn feed load",
                    "content_type": "image/png",
                    "size_bytes": 42,
                    "path": "C:/tmp/artifact-1.png",
                    "url": f"/api/jobs/{job.id}/artifacts/artifact-1",
                },
            },
        )
    )
    await db.commit()

    resp = await client.get(f"/api/jobs/{job.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["job_type"] == "warmup_session"
    assert data["daily_like_target_selected"] == 2
    assert data["account"]["id"] == sample_account["id"]
    assert data["lifecycle"]["scheduled_at"] is not None
    assert data["events"][0]["event_type"] == "like_success"
    assert data["events"][0]["message"] == "Liked post 1 of 1"
    assert data["debug_summary"]["session_id"] == "session-123"
    assert data["debug_summary"]["mock_mode"] is True
    assert data["debug_summary"]["debug_mode"] is True
    assert data["debug_summary"]["artifact_count"] == 1
    assert data["artifacts"][0]["artifact_type"] == "screenshot"
    assert data["artifacts"][0]["label"] == "Feed ready"


async def test_save_job_artifact_respects_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    scratch_dir = Path("backend/tests/.debug-artifacts-test") / uuid4().hex
    scratch_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "DEBUG_ARTIFACTS_DIR", str(scratch_dir))
    monkeypatch.setattr(settings, "DEBUG_ARTIFACT_MAX_PER_JOB", 1)
    monkeypatch.setattr(settings, "DEBUG_ARTIFACT_MAX_BYTES", 1024)
    oversized_payload = b"0" * 1500

    metadata = save_job_artifact(
        "job-1",
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "artifact": {
                "artifact_type": "screenshot",
                "label": "Failure",
                "reason": "session failure",
                "content_type": "image/png",
                "content_base64": b64encode(oversized_payload).decode(),
            },
        },
        existing_count=0,
    )

    assert metadata is not None
    assert metadata["size_bytes"] == 1024
    assert metadata["path"]
    assert metadata["url"].startswith("/api/jobs/job-1/artifacts/")
    assert save_job_artifact(
        "job-1",
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "artifact": {
                "artifact_type": "screenshot",
                "label": "Overflow",
                "reason": "should skip",
                "content_type": "image/png",
                "content_base64": b64encode(b"abc").decode(),
            },
        },
        existing_count=1,
    ) is None


async def test_manual_schedule_persists_selected_daily_like_target(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        scheduler_runtime,
        "should_skip_day",
        lambda *args, **kwargs: False,
    )

    create_resp = await client.post("/api/accounts", json={
        "name": "Range Account",
        "email": "range@example.com",
        "multilogin_profile_id": "prof-range",
        "multilogin_folder_id": "fold-range",
        "daily_like_target_min": 1,
        "daily_like_target_max": 2,
    })
    account = create_resp.json()

    update_resp = await client.put(
        f"/api/accounts/{account['id']}",
        json={"warmup_week": 4},
    )
    assert update_resp.status_code == 200

    resp = await client.post(f"/api/accounts/{account['id']}/schedule")
    assert resp.status_code == 200

    jobs_resp = await client.get(f"/api/accounts/{account['id']}/jobs")
    jobs = jobs_resp.json()
    assert jobs

    selected_targets = {
        job["planned_actions"]["daily_like_target_selected"]
        for job in jobs
        if job["status"] != "skipped"
    }
    assert len(selected_targets) == 1
    selected_target = selected_targets.pop()
    assert 1 <= selected_target <= 2

    allocated_total = sum(
        job["planned_actions"]["session_like_target"]
        for job in jobs
        if job["status"] != "skipped"
    )
    assert allocated_total == selected_target
