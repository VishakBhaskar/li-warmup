import statistics

import pytest

from worker.human_engine import HumanBehaviorEngine


def _engine(seed="test-seed", date="2026-03-16", session=0):
    return HumanBehaviorEngine(seed, date, session)


# ── Determinism ───────────────────────────────────────────────────

def test_deterministic_seeding():
    e1 = _engine()
    e2 = _engine()
    assert e1.reading_pause_ms() == e2.reading_pause_ms()
    assert e1.inter_action_delay_ms() == e2.inter_action_delay_ms()
    assert e1.scroll_params() == e2.scroll_params()
    assert e1.should_back_scroll() == e2.should_back_scroll()
    assert e1.should_random_mouse_move() == e2.should_random_mouse_move()
    assert e1.transition_delay_ms() == e2.transition_delay_ms()


def test_different_profiles_different_output():
    e1 = _engine(seed="profile-aaa")
    e2 = _engine(seed="profile-bbb")
    # Collect several outputs — at least one should differ
    vals1 = [e1.reading_pause_ms() for _ in range(5)]
    vals2 = [e2.reading_pause_ms() for _ in range(5)]
    assert vals1 != vals2


def test_different_days_different_output():
    e1 = _engine(date="2026-03-16")
    e2 = _engine(date="2026-03-17")
    vals1 = [e1.reading_pause_ms() for _ in range(5)]
    vals2 = [e2.reading_pause_ms() for _ in range(5)]
    assert vals1 != vals2


# ── Range checks ──────────────────────────────────────────────────

def test_reading_pause_range():
    e = _engine()
    for _ in range(1000):
        v = e.reading_pause_ms()
        assert 800 <= v <= 5000, f"reading_pause_ms={v} out of range"


def test_inter_action_delay_range():
    e = _engine()
    for _ in range(1000):
        v = e.inter_action_delay_ms()
        assert 50 <= v <= 30000, f"inter_action_delay_ms={v} out of range"


def test_transition_delay_range():
    e = _engine()
    for _ in range(1000):
        v = e.transition_delay_ms()
        assert 3000 <= v <= 15000, f"transition_delay_ms={v} out of range"


def test_session_duration_range():
    e = _engine()
    for _ in range(200):
        v = e.session_duration_minutes(target=15.0)
        assert 8.0 <= v <= 40.0, f"session_duration={v} out of range"


# ── Scroll params ─────────────────────────────────────────────────

def test_scroll_params_valid():
    e = _engine()
    for _ in range(100):
        p = e.scroll_params()
        assert 300 <= p["total_px"] <= 700
        assert len(p["chunks"]) == len(p["chunk_delays_ms"])
        assert sum(p["chunks"]) == p["total_px"]
        for c in p["chunks"]:
            assert 1 <= c <= 120  # last chunk can be < 30
        for d in p["chunk_delays_ms"]:
            assert 50 <= d <= 150


# ── Probability checks ───────────────────────────────────────────

def test_back_scroll_probability():
    e = _engine()
    hits = sum(1 for _ in range(10000) if e.should_back_scroll())
    rate = hits / 10000
    assert 0.12 <= rate <= 0.18, f"back_scroll rate={rate:.3f}"


def test_random_mouse_probability():
    e = _engine()
    hits = sum(1 for _ in range(10000) if e.should_random_mouse_move())
    rate = hits / 10000
    assert 0.17 <= rate <= 0.23, f"random_mouse rate={rate:.3f}"


def test_skip_action_probability():
    e = _engine()
    hits = sum(1 for _ in range(10000) if e.should_skip_action())
    rate = hits / 10000
    assert 0.03 <= rate <= 0.07, f"skip_action rate={rate:.3f}"


# ── Click offset ──────────────────────────────────────────────────

def test_click_offset_distribution():
    e = _engine()
    xs, ys = [], []
    for _ in range(1000):
        ox, oy = e.click_offset(100, 40)
        xs.append(ox)
        ys.append(oy)
    # Most offsets within ±40% of element dimension (clamped range)
    assert all(-40 <= x <= 40 for x in xs)
    assert all(-16 <= y <= 16 for y in ys)
    # Standard deviation should be roughly 12% of dimension
    assert 5 < statistics.stdev(xs) < 20
    assert 2 < statistics.stdev(ys) < 8


# ── Shuffle ───────────────────────────────────────────────────────

def test_shuffle_actions_deterministic():
    e1 = _engine()
    e2 = _engine()
    actions = ["scroll", "like", "view_profile", "idle", "scroll", "like"]
    assert e1.shuffle_actions(actions[:]) == e2.shuffle_actions(actions[:])


def test_shuffle_actions_different_seeds():
    e1 = _engine(seed="aaa")
    e2 = _engine(seed="bbb")
    actions = ["scroll", "like", "view_profile", "idle", "scroll", "like"]
    s1 = e1.shuffle_actions(actions[:])
    s2 = e2.shuffle_actions(actions[:])
    # Not guaranteed to differ every time, but very likely with 6 items
    # Run multiple times to be safe
    any_different = False
    for _ in range(10):
        e1 = _engine(seed=f"aaa-{_}")
        e2 = _engine(seed=f"bbb-{_}")
        if e1.shuffle_actions(actions[:]) != e2.shuffle_actions(actions[:]):
            any_different = True
            break
    assert any_different, "Shuffles should differ with different seeds"
