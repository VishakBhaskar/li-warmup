"""Base class for all LinkedIn actions.

Provides shared helpers for human-like mouse movement (Bezier curves),
resilient element selection, progress reporting, and pacing delays.
"""
import logging
import math
from typing import Any

from worker.human_engine import HumanBehaviorEngine

logger = logging.getLogger(__name__)


# ── Bezier curve mouse movement ───────────────────────────────────

def _bezier_curve(
    start: tuple[float, float],
    end: tuple[float, float],
    rng: Any,
    num_points: int = 50,
) -> list[tuple[float, float]]:
    """Generate a cubic Bezier path between two points.

    Two random control points are offset from the straight line to
    produce a natural-looking arc.
    """
    sx, sy = start
    ex, ey = end
    dist = math.hypot(ex - sx, ey - sy)
    spread = max(20, dist * 0.25)

    cx1 = sx + (ex - sx) * 0.25 + rng.gauss(0, spread)
    cy1 = sy + (ey - sy) * 0.25 + rng.gauss(0, spread)
    cx2 = sx + (ex - sx) * 0.75 + rng.gauss(0, spread)
    cy2 = sy + (ey - sy) * 0.75 + rng.gauss(0, spread)

    points: list[tuple[float, float]] = []
    for i in range(num_points):
        t = i / max(num_points - 1, 1)
        x = (
            (1 - t) ** 3 * sx
            + 3 * (1 - t) ** 2 * t * cx1
            + 3 * (1 - t) * t ** 2 * cx2
            + t ** 3 * ex
        )
        y = (
            (1 - t) ** 3 * sy
            + 3 * (1 - t) ** 2 * t * cy1
            + 3 * (1 - t) * t ** 2 * cy2
            + t ** 3 * ey
        )
        points.append((x, y))
    return points


# ── Resilient element finder ──────────────────────────────────────

async def find_element_resilient(
    page: Any,
    selectors: list[str],
) -> Any | None:
    """Try each selector in order and return the first locator with count > 0."""
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if await loc.count() > 0:
                return loc
        except Exception:
            continue
    return None


# ── BaseAction ────────────────────────────────────────────────────

class BaseAction:
    """Shared behaviour for all LinkedIn warm-up actions."""

    def __init__(
        self,
        page: Any,
        engine: HumanBehaviorEngine,
        ws_client: Any,
        job_id: str,
        account_id: str,
    ) -> None:
        self.page = page
        self.engine = engine
        self.ws = ws_client
        self.job_id = job_id
        self.account_id = account_id

        # Track current mouse position for Bezier start points
        self._mouse_x: float = 400.0
        self._mouse_y: float = 300.0

    async def _report_progress(self, action_type: str, detail: dict[str, Any]) -> None:
        await self.ws.send_job_progress(self.job_id, action_type, detail)

    async def _human_wait(self, ms: int) -> None:
        await self.page.wait_for_timeout(ms)

    async def _move_mouse_naturally(self, x: float, y: float) -> None:
        """Move the mouse along a Bezier curve to (x, y)."""
        rng = self.engine._action_rng()

        # Fewer points for short distances
        dist = math.hypot(x - self._mouse_x, y - self._mouse_y)
        num_points = max(10, min(60, int(dist / 10)))

        points = _bezier_curve(
            (self._mouse_x, self._mouse_y), (x, y), rng, num_points
        )

        for px, py in points:
            await self.page.mouse.move(px, py)
            # Tiny delay between moves (2-5 ms) so it looks like real movement
            await self.page.wait_for_timeout(rng.randint(2, 5))

        self._mouse_x = x
        self._mouse_y = y

    async def _click_element(
        self,
        locator: Any,
        rng: Any | None = None,
    ) -> bool:
        """Move to an element with a Bezier curve and click it.

        Returns True if the click succeeded, False otherwise.
        """
        if rng is None:
            rng = self.engine._action_rng()

        try:
            box = await locator.bounding_box()
            if not box:
                # Fallback: direct click
                await locator.click()
                return True

            ox, oy = self.engine.click_offset(box["width"], box["height"])
            tx = box["x"] + box["width"] / 2 + ox
            ty = box["y"] + box["height"] / 2 + oy

            await self._move_mouse_naturally(tx, ty)
            await self._human_wait(rng.randint(80, 350))
            await self.page.mouse.click(tx, ty)
            return True
        except Exception as exc:
            logger.warning("_click_element failed: %s", exc)
            return False
