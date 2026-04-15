from __future__ import annotations

from copy import deepcopy
from typing import Any


PERSONA_LIBRARY: dict[str, dict[str, Any]] = {
    "fast_scroller": {
        "label": "Fast Scroller",
        "preferred_active_window": {"start": 8, "end": 12},
        "scroll_px_per_sec_range": [300, 600],
        "reading_pause_ms_range": [600, 2200],
        "profile_dwell_seconds_range": [10, 20],
        "session_duration_minutes_range": [8, 15],
        "weekend_policy": {
            "sat_run_probability": 0.30,
            "sun_run_probability": 0.10,
            "intensity_multiplier": 0.60,
        },
        "skip_day_policy": {
            "after_week": 2,
            "weekday_skip_probability": 0.10,
        },
        "like_rate": 0.15,
    },
    "deep_reader": {
        "label": "Deep Reader",
        "preferred_active_window": {"start": 12, "end": 16},
        "scroll_px_per_sec_range": [80, 180],
        "reading_pause_ms_range": [2500, 9000],
        "profile_dwell_seconds_range": [20, 35],
        "session_duration_minutes_range": [20, 40],
        "weekend_policy": {
            "sat_run_probability": 0.35,
            "sun_run_probability": 0.15,
            "intensity_multiplier": 0.70,
        },
        "skip_day_policy": {
            "after_week": 2,
            "weekday_skip_probability": 0.18,
        },
        "like_rate": 0.35,
    },
    "casual_browser": {
        "label": "Casual Browser",
        "preferred_active_window": {"start": 17, "end": 22},
        "scroll_px_per_sec_range": [150, 350],
        "reading_pause_ms_range": [1000, 5000],
        "profile_dwell_seconds_range": [12, 26],
        "session_duration_minutes_range": [8, 20],
        "weekend_policy": {
            "sat_run_probability": 0.30,
            "sun_run_probability": 0.10,
            "intensity_multiplier": 0.65,
        },
        "skip_day_policy": {
            "after_week": 2,
            "weekday_skip_probability": 0.15,
        },
        "like_rate": 0.20,
    },
    "power_user": {
        "label": "Power User",
        "preferred_active_window": {"start": 9, "end": 18},
        "scroll_px_per_sec_range": [200, 400],
        "reading_pause_ms_range": [1200, 4200],
        "profile_dwell_seconds_range": [15, 28],
        "session_duration_minutes_range": [15, 30],
        "weekend_policy": {
            "sat_run_probability": 0.25,
            "sun_run_probability": 0.10,
            "intensity_multiplier": 0.55,
        },
        "skip_day_policy": {
            "after_week": 2,
            "weekday_skip_probability": 0.12,
        },
        "like_rate": 0.25,
    },
}

DEFAULT_PERSONA_TYPE = "casual_browser"


def list_persona_types() -> list[str]:
    return list(PERSONA_LIBRARY.keys())


def get_persona_template(persona_type: str | None) -> dict[str, Any]:
    key = persona_type or DEFAULT_PERSONA_TYPE
    template = PERSONA_LIBRARY.get(key, PERSONA_LIBRARY[DEFAULT_PERSONA_TYPE])
    return deepcopy(template)


def build_persona_config(persona_type: str | None) -> dict[str, Any]:
    template = get_persona_template(persona_type)
    return {
        "type": persona_type or DEFAULT_PERSONA_TYPE,
        **template,
    }
