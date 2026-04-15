import os

# Ensure mock mode is on before any worker imports
os.environ["MOCK_MODE"] = "true"

import pytest

from worker.mock_multilogin import MockMultiloginClient
from worker.job_executor import JobExecutor

pytestmark = pytest.mark.asyncio


class StubWS:
    """Minimal stub of WorkerWSClient that records all calls."""

    def __init__(self):
        self.events: list[tuple] = []

    async def send_job_started(self, job_id, **kwargs):
        self.events.append(("started", job_id))

    async def send_job_progress(self, job_id, action, detail=None):
        self.events.append(("progress", action))

    async def send_job_completed(self, job_id, result=None, **kwargs):
        self.events.append(("completed", result))

    async def send_job_failed(self, job_id, error, **kwargs):
        self.events.append(("failed", error))

    async def send_account_logged_out(self, account_id, detail="", **kwargs):
        self.events.append(("logged_out", account_id))

    async def send_account_login_ok(self, account_id, **kwargs):
        self.events.append(("login_ok", account_id))

    async def send_job_artifact(self, job_id, **kwargs):
        self.events.append(("artifact", job_id, kwargs))


def _job_payload(**overrides):
    base = {
        "job_id": "aaaa1111-0000-0000-0000-000000000001",
        "account_id": "bbbb2222-0000-0000-0000-000000000001",
        "multilogin_profile_id": "cccc3333",
        "multilogin_folder_id": "dddd4444",
        "planned_actions": {
            "action_order": ["scroll", "like", "idle"],
            "scrolls": 1,
            "likes": 1,
            "session_duration_target_minutes": 0.15,
        },
        "warmup_week": 1,
        "account_name": "Test User",
        "persona_seed": "test-persona-seed",
        "session_index": 0,
    }
    base.update(overrides)
    return base


async def test_normal_execution():
    ws = StubWS()
    executor = JobExecutor(mlx_client=MockMultiloginClient(), ws_client=ws)

    await executor.execute(_job_payload())

    types = [e[0] for e in ws.events]
    assert types[0] == "started"
    assert "login_ok" in types
    assert "completed" in types
    assert "failed" not in types

    # The completed result should have action counts
    completed_event = next(e for e in ws.events if e[0] == "completed")
    result = completed_event[1]
    assert isinstance(result, dict)
    assert result.get("scrolls", 0) >= 0
    assert result.get("likes", 0) >= 0


async def test_logged_out_detection():
    ws = StubWS()
    executor = JobExecutor(mlx_client=MockMultiloginClient(), ws_client=ws)

    await executor.execute(_job_payload(account_name="some logged-out user"))

    types = [e[0] for e in ws.events]
    assert "logged_out" in types
    assert "failed" in types
    assert "completed" not in types


async def test_error_handling():
    ws = StubWS()
    executor = JobExecutor(mlx_client=MockMultiloginClient(), ws_client=ws)

    await executor.execute(_job_payload(account_name="error-test bot"))

    types = [e[0] for e in ws.events]
    assert "failed" in types
    assert "completed" not in types

    failed_event = next(e for e in ws.events if e[0] == "failed")
    assert "Simulated error" in failed_event[1]
