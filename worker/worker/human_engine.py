"""Human-like behavior simulation engine.

Every random decision flows through a seeded RNG so that
behaviour is deterministic per persona + day + session but still
looks organic and varied.
"""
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
    ) -> None:
        session_seed = hashlib.sha256(
            f"{persona_seed}:{date_str}:session:{session_index}".encode()
        ).hexdigest()
        self.rng = random.Random(int(session_seed, 16))

        self._action_counter = 0
        self.persona_seed = persona_seed
        self.date_str = date_str
        self.session_index = session_index

    # ── Sub-seeding ───────────────────────────────────────────────

    def _action_rng(self) -> random.Random:
        """Return a fresh RNG for the next action."""
        self._action_counter += 1
        seed = hashlib.sha256(
            f"{self.persona_seed}:{self.date_str}:{self.session_index}"
            f":action:{self._action_counter}".encode()
        ).hexdigest()
        return random.Random(int(seed, 16))

    # ── Timing distributions ──────────────────────────────────────

    def reading_pause_ms(self) -> int:
        """Log-normal pause for 'reading' content. ~800-5000 ms."""
        rng = self._action_rng()
        val = rng.lognormvariate(mu=7.6, sigma=0.4)  # median ~2000ms
        return int(max(800, min(5000, val)))

    def inter_action_delay_ms(self) -> int:
        """Thinking pause between sub-actions. Heavy right tail, 50-30000 ms."""
        rng = self._action_rng()
        val = rng.lognormvariate(mu=4.6, sigma=0.5)  # median ~100ms
        return int(max(50, min(30000, val)))

    def transition_delay_ms(self) -> int:
        """Pause between different action types. 3000-15000 ms."""
        rng = self._action_rng()
        return rng.randint(3000, 15000)

    def session_duration_minutes(self, target: float = 15.0) -> float:
        """Log-normal session length centered around *target*. 8-40 min."""
        rng = self._action_rng()
        mu = math.log(target)
        val = rng.lognormvariate(mu=mu, sigma=0.25)
        return max(8.0, min(40.0, val))

    # ── Scroll parameters ─────────────────────────────────────────

    def scroll_params(self) -> dict[str, Any]:
        """Generate chunked scroll parameters."""
        rng = self._action_rng()
        total_px = rng.randint(300, 700)
        chunks: list[int] = []
        delays: list[int] = []
        remaining = total_px
        while remaining > 0:
            chunk = min(remaining, rng.randint(30, 120))
            chunks.append(chunk)
            delays.append(rng.randint(50, 150))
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

    # ── Mouse movement ────────────────────────────────────────────

    def should_random_mouse_move(self) -> bool:
        return self._action_rng().random() < 0.20

    def random_mouse_target(self) -> tuple[int, int]:
        rng = self._action_rng()
        return rng.randint(100, 800), rng.randint(100, 600)

    def click_offset(
        self, element_width: float, element_height: float
    ) -> tuple[float, float]:
        """Gaussian offset from element center (sigma = 12% of dims)."""
        rng = self._action_rng()
        ox = rng.gauss(0, element_width * 0.12)
        oy = rng.gauss(0, element_height * 0.12)
        # Clamp so we don't click outside the element
        ox = max(-element_width * 0.4, min(element_width * 0.4, ox))
        oy = max(-element_height * 0.4, min(element_height * 0.4, oy))
        return ox, oy

    # ── Decision helpers ──────────────────────────────────────────

    def should_skip_action(self) -> bool:
        """5 % chance the human changes their mind."""
        return self._action_rng().random() < 0.05

    def shuffle_actions(self, actions: list[str]) -> list[str]:
        """Fisher-Yates shuffle using the session RNG."""
        a = list(actions)
        for i in range(len(a) - 1, 0, -1):
            j = self.rng.randint(0, i)
            a[i], a[j] = a[j], a[i]
        return a


from worker.human_engine_runtime import *  # noqa: F401,F403,E402
