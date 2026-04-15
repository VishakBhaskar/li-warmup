import hashlib
import random

import pytest

from app.services.personas import build_persona_config
from app.services.scheduler import (
    plan_session_actions,
    resolve_daily_like_target,
    should_skip_day,
)

pytestmark = pytest.mark.asyncio


def _make_rng(seed_str: str) -> random.Random:
    digest = hashlib.sha256(seed_str.encode()).hexdigest()
    return random.Random(int(digest, 16))


async def test_week1_plan_is_passive_only() -> None:
    plan = plan_session_actions(
        1,
        _make_rng("week1"),
        build_persona_config("casual_browser"),
    )

    assert plan["version"] == 2
    assert plan["blocks"][0]["block_type"] == "passive_start"
    assert plan["blocks"][-1]["block_type"] == "passive_end"
    assert plan["max_totals"]["like"] == 0
    assert plan["max_totals"]["view_profile"] == 0
    assert all(
        action["type"] in {"scroll", "idle"}
        for block in plan["blocks"]
        for action in block["actions"]
    )


async def test_plans_start_and_end_with_passive_blocks() -> None:
    plan = plan_session_actions(
        4,
        _make_rng("week4"),
        build_persona_config("power_user"),
    )

    assert plan["blocks"][0]["block_type"] == "passive_start"
    assert plan["blocks"][-1]["block_type"] == "passive_end"
    assert plan["max_totals"]["scroll"] >= 5
    assert plan["max_totals"]["like"] >= 1


async def test_plan_is_deterministic_for_same_seed() -> None:
    persona = build_persona_config("deep_reader")
    plan1 = plan_session_actions(3, _make_rng("same-seed"), persona)
    plan2 = plan_session_actions(3, _make_rng("same-seed"), persona)
    assert plan1 == plan2


async def test_daily_like_target_is_deterministic() -> None:
    target1 = resolve_daily_like_target(1, 3, 4, _make_rng("daily-like-target"))
    target2 = resolve_daily_like_target(1, 3, 4, _make_rng("daily-like-target"))
    assert target1 == target2


async def test_passive_only_week_keeps_like_target_at_zero() -> None:
    plan = plan_session_actions(
        1,
        _make_rng("week1-forced-like-target"),
        build_persona_config("casual_browser"),
        like_target=3,
    )

    assert plan["max_totals"]["like"] == 0


async def test_persona_affects_plan_shape() -> None:
    seed = "persona-shape"
    deep_reader = plan_session_actions(3, _make_rng(seed), build_persona_config("deep_reader"))
    fast_scroller = plan_session_actions(3, _make_rng(seed), build_persona_config("fast_scroller"))

    assert deep_reader["session_duration_target_minutes"] != fast_scroller["session_duration_target_minutes"]
    assert deep_reader["session_duration_target_minutes"] > fast_scroller["session_duration_target_minutes"]


async def test_skip_day_probability_tracks_persona_policy() -> None:
    persona = build_persona_config("casual_browser")
    weekday_skips = 0
    weekend_skips = 0
    sample_size = 1000

    for index in range(sample_size):
        weekday_rng = _make_rng(f"weekday-{index}")
        weekend_rng = _make_rng(f"weekend-{index}")
        if should_skip_day(3, 0, weekday_rng, persona):
            weekday_skips += 1
        if should_skip_day(3, 6, weekend_rng, persona):
            weekend_skips += 1

    weekday_rate = weekday_skips / sample_size
    weekend_rate = weekend_skips / sample_size

    assert 0.08 < weekday_rate < 0.22
    assert 0.80 < weekend_rate < 0.95
