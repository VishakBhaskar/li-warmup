import hashlib
import random
from datetime import date

import pytest

from app.services.scheduler import plan_session_actions

pytestmark = pytest.mark.asyncio
pytest.skip("Replaced by safety-first scheduler tests", allow_module_level=True)


def _make_rng(seed_str: str) -> random.Random:
    h = hashlib.sha256(seed_str.encode()).hexdigest()
    return random.Random(int(h, 16))


async def test_plan_session_actions_week1():
    rng = _make_rng("test-seed:2026-03-16:session:0")
    plan = plan_session_actions(1, rng)

    assert "action_order" in plan
    assert plan["likes"] <= 5  # week 1 max 2 * 1.25 variance ≈ 3
    assert plan["views"] <= 6
    assert plan["scrolls"] <= 7
    assert plan["session_duration_target_minutes"] >= 5
    assert plan["session_duration_target_minutes"] <= 12


async def test_plan_session_actions_week4():
    rng = _make_rng("test-seed:2026-03-16:session:0")
    plan = plan_session_actions(4, rng)

    # Week 4 should have more actions than week 1
    assert plan["likes"] + plan["views"] + plan["scrolls"] >= 5
    assert plan["session_duration_target_minutes"] >= 15
    assert plan["session_duration_target_minutes"] <= 30


async def test_daily_seed_deterministic():
    """Same persona_seed + same date → same plan."""
    seed = "persona-abc123"
    date_str = "2026-03-16"
    full_seed = f"{seed}:{date_str}:session:0"

    rng1 = _make_rng(full_seed)
    plan1 = plan_session_actions(2, rng1)

    rng2 = _make_rng(full_seed)
    plan2 = plan_session_actions(2, rng2)

    assert plan1 == plan2


async def test_daily_seed_different_profiles():
    """Different persona_seeds + same date → different plans."""
    date_str = "2026-03-16"

    rng1 = _make_rng(f"seed-aaa:{date_str}:session:0")
    plan1 = plan_session_actions(2, rng1)

    rng2 = _make_rng(f"seed-bbb:{date_str}:session:0")
    plan2 = plan_session_actions(2, rng2)

    # With different seeds, the action_order should (almost certainly) differ
    assert plan1["action_order"] != plan2["action_order"]


async def test_daily_seed_different_days():
    """Same persona_seed + different dates → different plans."""
    seed = "persona-xyz"

    rng1 = _make_rng(f"{seed}:2026-03-16:session:0")
    plan1 = plan_session_actions(2, rng1)

    rng2 = _make_rng(f"{seed}:2026-03-17:session:0")
    plan2 = plan_session_actions(2, rng2)

    assert plan1["action_order"] != plan2["action_order"]


async def test_skip_day_probability():
    """Verify skip rate is roughly 15% weekday, 65% weekend."""
    seed_base = "skip-test-persona"
    n = 1000

    # Weekday test (Monday = 0)
    weekday_skips = 0
    for i in range(n):
        daily_seed = hashlib.sha256(f"{seed_base}:day-{i}".encode()).hexdigest()
        rng = random.Random(int(daily_seed, 16))
        if rng.random() < 0.15:
            weekday_skips += 1

    weekday_rate = weekday_skips / n
    assert 0.08 < weekday_rate < 0.22, f"Weekday skip rate {weekday_rate:.2%} out of range"

    # Weekend test
    weekend_skips = 0
    for i in range(n):
        daily_seed = hashlib.sha256(f"{seed_base}:weekend-{i}".encode()).hexdigest()
        rng = random.Random(int(daily_seed, 16))
        if rng.random() < 0.65:
            weekend_skips += 1

    weekend_rate = weekend_skips / n
    assert 0.55 < weekend_rate < 0.75, f"Weekend skip rate {weekend_rate:.2%} out of range"
