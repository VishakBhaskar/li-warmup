import os

os.environ["MOCK_MODE"] = "true"

import pytest

from worker.human_engine import HumanBehaviorEngine
from worker.job_executor import JobExecutor
from worker.mock_browser import MockBrowser
from worker.mock_multilogin import MockMultiloginClient

pytestmark = pytest.mark.asyncio


class StubWS:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    async def send_job_started(self, job_id, **kwargs):
        self.events.append(("started", job_id))

    async def send_job_progress(self, job_id, action, detail=None):
        self.events.append(("progress", action, detail or {}))

    async def send_job_completed(self, job_id, result=None, **kwargs):
        self.events.append(("completed", result or {}))

    async def send_job_failed(self, job_id, error, **kwargs):
        self.events.append(("failed", error))

    async def send_account_logged_out(self, account_id, detail="", **kwargs):
        self.events.append(("logged_out", account_id, detail))

    async def send_account_login_ok(self, account_id, **kwargs):
        self.events.append(("login_ok", account_id))

    async def send_job_artifact(self, job_id, **kwargs):
        self.events.append(("artifact", job_id, kwargs))


async def test_run_session_never_exceeds_max_totals() -> None:
    ws = StubWS()
    executor = JobExecutor(mlx_client=MockMultiloginClient(), ws_client=ws)
    page = MockBrowser(logged_in=True).contexts[0].pages[0]
    engine = HumanBehaviorEngine("seed", "2026-04-08", 0, {"type": "casual_browser"})

    async def navigation_guard() -> None:
        return None

    results = await executor._run_session(
        job_id="job-1",
        account_id="acct-1",
        page=page,
        engine=engine,
        planned={
            "version": 2,
            "blocks": [
                {"block_type": "passive_start", "actions": [{"type": "scroll", "count": 2}]},
                {"block_type": "engagement", "actions": [{"type": "like", "count": 3}]},
                {"block_type": "passive_end", "actions": [{"type": "idle", "count": 2}]},
            ],
            "max_totals": {"scroll": 1, "like": 1, "view_profile": 0, "idle": 1},
            "session_duration_target_minutes": 12,
        },
        warmup_week=3,
        runtime_settings={"session_timeout_minutes": 45},
        navigation_guard=navigation_guard,
        session_id="session-1",
    )

    assert results["scrolls"] <= 1
    assert results["likes"] <= 1
    assert results["idles"] <= 1
    assert results["remaining_max_totals"]["like"] >= 0


async def test_legacy_plan_normalizes_to_passive_edges() -> None:
    ws = StubWS()
    executor = JobExecutor(mlx_client=MockMultiloginClient(), ws_client=ws)

    plan = executor._normalize_plan(
        {
            "action_order": ["scroll", "like", "view_profile", "idle"],
            "scrolls": 3,
            "likes": 2,
            "views": 1,
            "session_duration_target_minutes": 10,
        },
        warmup_week=3,
    )

    assert plan["blocks"][0]["block_type"] == "passive_start"
    assert plan["blocks"][-1]["block_type"] == "passive_end"
    assert plan["max_totals"]["like"] == 2
    assert plan["max_totals"]["view_profile"] == 1
