"""View profile action with navigation safety checks."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from worker.actions.base import BaseAction, find_element_resilient
from worker.actions.scroll import ScrollAction

logger = logging.getLogger(__name__)

_PROFILE_LINK_SELECTORS = [
    'a.app-aware-link[href*="/in/"]',
    'a[href*="/in/"][data-field="entity_urn"]',
    'a[href*="linkedin.com/in/"]',
]


class ViewProfileAction(BaseAction):
    """Navigate to profiles found in the feed and browse them."""

    def __init__(
        self,
        page: Any,
        engine: Any,
        ws_client: Any,
        job_id: str,
        account_id: str,
        navigation_guard: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__(page, engine, ws_client, job_id, account_id)
        self.navigation_guard = navigation_guard

    async def execute(self, count: int) -> int:
        viewed = 0

        for _ in range(count):
            if self.engine.should_skip_action():
                await self._report_progress(
                    "view_profile",
                    {
                        "viewed": viewed,
                        "target": count,
                        "event_type": "profile_view_skip",
                        "status": "skipped",
                        "message": "Skipped a profile view opportunity",
                    },
                )
                continue

            rng = self.engine._action_rng()
            link_loc = await find_element_resilient(self.page, _PROFILE_LINK_SELECTORS)
            if link_loc is None:
                scroller = ScrollAction(
                    self.page, self.engine, self.ws, self.job_id, self.account_id
                )
                await scroller.execute(2)
                link_loc = await find_element_resilient(self.page, _PROFILE_LINK_SELECTORS)
                if link_loc is None:
                    continue

            link_count = await link_loc.count()
            if link_count == 0:
                continue

            idx = rng.randint(0, min(link_count - 1, 5))
            link = link_loc.nth(idx)

            try:
                href = await link.get_attribute("href")
                if not href or "/in/" not in str(href):
                    continue

                await self._report_progress(
                    "view_profile",
                    {
                        "viewed": viewed,
                        "target": count,
                        "url": href,
                        "event_type": "profile_view_start",
                        "status": "started",
                        "message": f"Opening profile {viewed + 1} of {count}",
                    },
                )
                clicked = await self._click_element(link, rng)
                if not clicked:
                    continue

                await self.page.wait_for_load_state("domcontentloaded")
                await self._human_wait(rng.randint(2000, 5000))
                if self.navigation_guard is not None:
                    await self.navigation_guard()

                scroll_passes = rng.randint(1, 3)
                for _ in range(scroll_passes):
                    await self.page.mouse.wheel(0, rng.randint(200, 500))
                    await self._human_wait(self.engine.reading_pause_ms())

                await self._human_wait(self.engine.profile_dwell_ms())

                viewed += 1
                await self._report_progress(
                    "view_profile",
                    {
                        "viewed": viewed,
                        "target": count,
                        "url": href,
                        "event_type": "profile_view_finish",
                        "status": "completed",
                        "message": f"Viewed profile {viewed} of {count}",
                    },
                )

                await self.page.go_back()
                await self.page.wait_for_load_state("domcontentloaded")
                if self.navigation_guard is not None:
                    await self.navigation_guard()
                await self._human_wait(rng.randint(1000, 3000))

            except Exception as exc:
                logger.warning("Failed to view profile: %s", exc)
                await self._report_progress(
                    "view_profile",
                    {
                        "viewed": viewed,
                        "target": count,
                        "event_type": "profile_view_failure",
                        "status": "failed",
                        "message": f"Profile view failed: {exc}",
                    },
                )
                try:
                    await self.page.goto("https://www.linkedin.com/feed/")
                    await self._human_wait(2000)
                    if self.navigation_guard is not None:
                        await self.navigation_guard()
                except Exception:
                    pass
                continue

            await self._human_wait(self.engine.inter_action_delay_ms())

        return viewed


__all__ = ["ViewProfileAction"]
