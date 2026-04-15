"""LinkedIn page state detection helpers."""

import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)

FEED_URL = "https://www.linkedin.com/feed/"
LOGOUT_PATTERNS = ("/login", "/authwall", "/uas/login", "/checkpoint", "/challenge")


class LoginDetector:
    """Multi-method check to determine whether a LinkedIn session is active."""

    async def check_login_status(self, page: Any) -> dict[str, Any]:
        try:
            return await self._do_check(page)
        except Exception as exc:
            logger.error("Login check error: %s", exc)
            return {
                "logged_in": False,
                "method": "error",
                "detail": str(exc),
            }

    async def check_current_page_status(self, page: Any) -> dict[str, Any]:
        try:
            url = page.url.lower()
        except Exception as exc:
            return {
                "logged_in": False,
                "method": "url_error",
                "detail": str(exc),
            }

        if any(pattern in url for pattern in LOGOUT_PATTERNS):
            return {
                "logged_in": False,
                "method": "url",
                "detail": f"Current URL is {page.url}",
            }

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
            logger.warning("Current-page DOM check failed: %s", exc)

        try:
            cookies = await page.context.cookies("https://www.linkedin.com")
            if any(cookie["name"] == "li_at" for cookie in cookies):
                return {
                    "logged_in": True,
                    "method": "cookie",
                    "detail": "li_at cookie present",
                }
        except Exception as exc:
            logger.warning("Current-page cookie check failed: %s", exc)

        return {
            "logged_in": "/feed" in url or "/in/" in url,
            "method": "url_fallback",
            "detail": f"Current URL is {page.url}",
        }

    async def _do_check(self, page: Any) -> dict[str, Any]:
        try:
            await page.goto(FEED_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception as exc:
            return {
                "logged_in": False,
                "method": "navigation_error",
                "detail": str(exc),
            }

        await asyncio.sleep(3)
        current_status = await self.check_current_page_status(page)
        if current_status["logged_in"]:
            return current_status
        if current_status["method"] == "url_fallback":
            return {
                "logged_in": False,
                "method": "unknown",
                "detail": f"Could not determine status. URL: {page.url}",
            }
        return current_status


__all__ = ["FEED_URL", "LOGOUT_PATTERNS", "LoginDetector"]
