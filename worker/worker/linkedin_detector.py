"""LinkedIn page state detection — determines if a profile is logged in."""
import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)

FEED_URL = "https://www.linkedin.com/feed/"

# URL patterns that indicate the user is logged out
LOGOUT_PATTERNS = ("/login", "/authwall", "/uas/login", "/checkpoint")


class LoginDetector:
    """Multi-method check to determine whether a LinkedIn session is active."""

    async def check_login_status(self, page: Any) -> dict[str, Any]:
        """Navigate to the feed and determine login state.

        Returns::

            {"logged_in": bool, "method": str, "detail": str}
        """
        try:
            return await self._do_check(page)
        except Exception as exc:
            logger.error("Login check error: %s", exc)
            return {
                "logged_in": False,
                "method": "error",
                "detail": str(exc),
            }

    async def _do_check(self, page: Any) -> dict[str, Any]:
        # 1. Navigate to the feed
        try:
            await page.goto(FEED_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception as exc:
            return {
                "logged_in": False,
                "method": "navigation_error",
                "detail": str(exc),
            }

        # 2. Wait for redirects to settle
        await asyncio.sleep(3)

        # 3. URL check
        url = page.url.lower()
        if any(pat in url for pat in LOGOUT_PATTERNS):
            return {
                "logged_in": False,
                "method": "url",
                "detail": f"Redirected to {page.url}",
            }

        if "/feed" in url:
            # Likely logged in, confirm with DOM check
            pass

        # 4. DOM check — look for logged-in / logged-out markers
        try:
            global_nav = await page.query_selector("#global-nav")
            if global_nav:
                return {
                    "logged_in": True,
                    "method": "dom",
                    "detail": "Found #global-nav",
                }

            login_input = await page.query_selector("input#username")
            if login_input:
                return {
                    "logged_in": False,
                    "method": "dom",
                    "detail": "Found login form",
                }
        except Exception as exc:
            logger.warning("DOM check failed: %s", exc)

        # 5. Cookie check — look for the li_at session cookie
        try:
            context = page.context
            cookies = await context.cookies("https://www.linkedin.com")
            li_at = any(c["name"] == "li_at" for c in cookies)
            if li_at:
                return {
                    "logged_in": True,
                    "method": "cookie",
                    "detail": "li_at cookie present",
                }
            else:
                return {
                    "logged_in": False,
                    "method": "cookie",
                    "detail": "li_at cookie missing",
                }
        except Exception as exc:
            logger.warning("Cookie check failed: %s", exc)

        # Fallback: if URL contains /feed, assume logged in
        if "/feed" in url:
            return {
                "logged_in": True,
                "method": "url_fallback",
                "detail": f"URL is {page.url}",
            }

        return {
            "logged_in": False,
            "method": "unknown",
            "detail": f"Could not determine status. URL: {page.url}",
        }


from worker.linkedin_detector_runtime import *  # noqa: F401,F403,E402
