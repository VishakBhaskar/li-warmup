"""View profile action — visit LinkedIn profiles from the feed."""
import logging
from typing import Any

from worker.actions.base import BaseAction, find_element_resilient
from worker.actions.scroll import ScrollAction

logger = logging.getLogger(__name__)

# Selectors for profile links in the feed
_PROFILE_LINK_SELECTORS = [
    'a.app-aware-link[href*="/in/"]',
    'a[href*="/in/"][data-field="entity_urn"]',
    'a[href*="linkedin.com/in/"]',
]


class ViewProfileAction(BaseAction):
    """Navigate to profiles found in the feed and browse them."""

    async def execute(self, count: int) -> int:
        """Attempt to view *count* profiles. Returns how many were viewed."""
        viewed = 0

        for i in range(count):
            if self.engine.should_skip_action():
                continue

            rng = self.engine._action_rng()

            # Find profile links
            link_loc = await find_element_resilient(
                self.page, _PROFILE_LINK_SELECTORS
            )
            if link_loc is None:
                # Scroll to load more content
                scroller = ScrollAction(
                    self.page, self.engine, self.ws, self.job_id, self.account_id
                )
                await scroller.execute(2)
                link_loc = await find_element_resilient(
                    self.page, _PROFILE_LINK_SELECTORS
                )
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

                # Click the profile link with Bezier mouse
                clicked = await self._click_element(link, rng)
                if not clicked:
                    continue

                # Wait for the profile page to load
                await self.page.wait_for_load_state("domcontentloaded")
                await self._human_wait(rng.randint(2000, 5000))

                # Scroll through the profile (reading their info)
                scroll_passes = rng.randint(1, 3)
                for _ in range(scroll_passes):
                    await self.page.mouse.wheel(0, rng.randint(200, 500))
                    await self._human_wait(self.engine.reading_pause_ms())

                viewed += 1
                await self._report_progress(
                    "view_profile",
                    {"viewed": viewed, "target": count, "url": href},
                )

                # Navigate back to the feed
                await self.page.go_back()
                await self.page.wait_for_load_state("domcontentloaded")
                await self._human_wait(rng.randint(1000, 3000))

            except Exception as exc:
                logger.warning("Failed to view profile: %s", exc)
                # Try to recover by navigating to feed
                try:
                    await self.page.goto("https://www.linkedin.com/feed/")
                    await self._human_wait(2000)
                except Exception:
                    pass
                continue

            # Inter-action delay
            await self._human_wait(self.engine.inter_action_delay_ms())

        return viewed


from worker.actions.view_profile_runtime import *  # noqa: F401,F403,E402
