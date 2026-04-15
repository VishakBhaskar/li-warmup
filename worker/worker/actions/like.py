"""Like action — like posts in the LinkedIn feed with human-like behaviour."""
import logging
from typing import Any

from worker.actions.base import BaseAction, find_element_resilient
from worker.actions.scroll import ScrollAction

logger = logging.getLogger(__name__)

# Multiple selectors for the "Like" button — LinkedIn changes markup often
_LIKE_SELECTORS = [
    'button.react-button__trigger[aria-pressed="false"]',
    'button[aria-label*="Like"][aria-pressed="false"]',
    'button.reactions-react-button:not(.react-button--active)',
    'span.react-button__text',
]


class LikeAction(BaseAction):
    """Like posts visible in the current feed."""

    async def execute(self, count: int) -> int:
        """Attempt to like *count* posts. Returns how many were liked."""
        liked = 0
        max_attempts = count * 3

        for attempt in range(max_attempts):
            if liked >= count:
                break

            # Find like buttons
            like_loc = await find_element_resilient(self.page, _LIKE_SELECTORS)
            if like_loc is None:
                # Nothing visible — scroll to load more
                scroller = ScrollAction(
                    self.page, self.engine, self.ws, self.job_id, self.account_id
                )
                await scroller.execute(1)
                continue

            button_count = await like_loc.count()
            if button_count == 0:
                scroller = ScrollAction(
                    self.page, self.engine, self.ws, self.job_id, self.account_id
                )
                await scroller.execute(1)
                continue

            rng = self.engine._action_rng()
            idx = rng.randint(0, min(button_count - 1, 3))
            button = like_loc.nth(idx)

            try:
                visible = await button.is_visible()
                if not visible:
                    continue

                await self._report_progress(
                    "like",
                    {
                        "liked": liked,
                        "target": count,
                        "attempt": attempt + 1,
                        "event_type": "like_attempted",
                        "status": "started",
                        "message": f"Attempting like {liked + 1} of {count}",
                    },
                )

                # Human indecisiveness — sometimes skip
                if self.engine.should_skip_action():
                    await self._report_progress(
                        "like",
                        {
                            "liked": liked,
                            "target": count,
                            "event_type": "like_skip",
                            "status": "skipped",
                            "message": "Skipped a like opportunity to keep behavior natural",
                        },
                    )
                    continue

                # Click with Bezier movement
                clicked = await self._click_element(button, rng)
                if not clicked:
                    continue

                liked += 1
                await self._report_progress(
                    "like",
                    {
                        "liked": liked,
                        "target": count,
                        "event_type": "like_success",
                        "status": "success",
                        "message": f"Liked post {liked} of {count}",
                    },
                )

                # Post-like reading pause
                await self._human_wait(self.engine.reading_pause_ms())

            except Exception as exc:
                logger.warning("Failed to like post: %s", exc)
                await self._report_progress(
                    "like",
                    {
                        "liked": liked,
                        "target": count,
                        "event_type": "like_failure",
                        "status": "failed",
                        "message": f"Like attempt failed: {exc}",
                    },
                )
                continue

            # Inter-action delay
            await self._human_wait(self.engine.inter_action_delay_ms())

        return liked
