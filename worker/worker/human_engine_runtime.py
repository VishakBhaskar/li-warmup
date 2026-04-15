"""Persona-aware human behavior simulation engine."""

import hashlib
import math
import random
from typing import Any


class HumanBehaviorEngine:
    """Core randomisation engine for human-like warmup behaviour."""

    def __init__(
        self,
        persona_seed: str,
        date_str: str,
        session_index: int,
        persona_profile: dict[str, Any] | None = None,
    ) -> None:
        session_seed = hashlib.sha256(
            f"{persona_seed}:{date_str}:session:{session_index}".encode()
        ).hexdigest()
        self.rng = random.Random(int(session_seed, 16))

        self._action_counter = 0
        self.persona_seed = persona_seed
        self.date_str = date_str
        self.session_index = session_index
        self.persona_profile = persona_profile or {}

    def _action_rng(self) -> random.Random:
        self._action_counter += 1
        seed = hashlib.sha256(
            f"{self.persona_seed}:{self.date_str}:{self.session_index}"
            f":action:{self._action_counter}".encode()
        ).hexdigest()
        return random.Random(int(seed, 16))

    def reading_pause_ms(self) -> int:
        rng = self._action_rng()
        if self.persona_profile:
            lo, hi = self._range("reading_pause_ms_range", 800, 5000)
            return int(rng.triangular(lo, hi, (lo + hi) / 2))
        val = rng.lognormvariate(mu=7.6, sigma=0.4)
        return int(max(800, min(5000, val)))

    def inter_action_delay_ms(self) -> int:
        rng = self._action_rng()
        val = rng.lognormvariate(mu=4.6, sigma=0.5)
        return int(max(50, min(30000, val)))

    def transition_delay_ms(self) -> int:
        rng = self._action_rng()
        if self.persona_profile:
            lo, hi = self._range("reading_pause_ms_range", 800, 5000)
            baseline = int(max(3000, lo * 1.5))
            ceiling = int(min(15000, hi * 2.5))
            return rng.randint(min(baseline, ceiling), max(baseline, ceiling))
        return rng.randint(3000, 15000)

    def session_duration_minutes(self, target: float = 15.0) -> float:
        rng = self._action_rng()
        mu = math.log(max(target, 1.0))
        val = rng.lognormvariate(mu=mu, sigma=0.25)
        if self.persona_profile:
            lo, hi = self._range("session_duration_minutes_range", 8, 40)
            return max(float(lo), min(float(hi), val))
        return max(8.0, min(40.0, val))

    def profile_dwell_ms(self) -> int:
        rng = self._action_rng()
        if self.persona_profile:
            lo, hi = self._range("profile_dwell_seconds_range", 10, 25)
            return int(rng.triangular(lo * 1000, hi * 1000, ((lo + hi) / 2) * 1000))
        return rng.randint(10_000, 25_000)

    def idle_wait_ms(self) -> int:
        rng = self._action_rng()
        if self.persona_profile:
            lo, hi = self._range("reading_pause_ms_range", 800, 5000)
            return int(rng.triangular(lo * 2, hi * 4, hi * 2))
        return rng.randint(10_000, 30_000)

    def scroll_params(self) -> dict[str, Any]:
        rng = self._action_rng()
        if self.persona_profile:
            speed_lo, speed_hi = self._range("scroll_px_per_sec_range", 150, 350)
            total_px = int(rng.triangular(speed_lo, speed_hi * 2, speed_hi))
            chunk_lo = max(20, speed_lo // 6)
            chunk_hi = max(chunk_lo + 1, speed_hi // 3)
            delay_lo = max(40, 250 - (speed_hi // 3))
            delay_hi = max(delay_lo + 1, 420 - (speed_lo // 4))
        else:
            total_px = rng.randint(300, 700)
            chunk_lo = 30
            chunk_hi = 120
            delay_lo = 50
            delay_hi = 150

        chunks: list[int] = []
        delays: list[int] = []
        remaining = total_px
        while remaining > 0:
            chunk = min(remaining, rng.randint(chunk_lo, chunk_hi))
            chunks.append(chunk)
            delays.append(rng.randint(delay_lo, delay_hi))
            remaining -= chunk
        return {
            "total_px": total_px,
            "chunks": chunks,
            "chunk_delays_ms": delays,
        }

    def should_back_scroll(self) -> bool:
        return self._action_rng().random() < 0.15

    def back_scroll_px(self) -> int:
        return self._action_rng().randint(50, 200)

    def should_random_mouse_move(self) -> bool:
        return self._action_rng().random() < 0.20

    def random_mouse_target(self) -> tuple[int, int]:
        rng = self._action_rng()
        return rng.randint(100, 800), rng.randint(100, 600)

    def click_offset(
        self, element_width: float, element_height: float
    ) -> tuple[float, float]:
        rng = self._action_rng()
        ox = rng.gauss(0, element_width * 0.12)
        oy = rng.gauss(0, element_height * 0.12)
        ox = max(-element_width * 0.4, min(element_width * 0.4, ox))
        oy = max(-element_height * 0.4, min(element_height * 0.4, oy))
        return ox, oy

    def should_skip_action(self) -> bool:
        return self._action_rng().random() < 0.05

    def shuffle_actions(self, actions: list[str]) -> list[str]:
        shuffled = list(actions)
        for index in range(len(shuffled) - 1, 0, -1):
            swap_index = self.rng.randint(0, index)
            shuffled[index], shuffled[swap_index] = (
                shuffled[swap_index],
                shuffled[index],
            )
        return shuffled

    def _range(self, key: str, fallback_lo: int, fallback_hi: int) -> tuple[int, int]:
        raw = self.persona_profile.get(key)
        if not isinstance(raw, list) or len(raw) < 2:
            return fallback_lo, fallback_hi
        try:
            lo = int(raw[0])
            hi = int(raw[1])
        except (TypeError, ValueError):
            return fallback_lo, fallback_hi
        return min(lo, hi), max(lo, hi)


__all__ = ["HumanBehaviorEngine"]
