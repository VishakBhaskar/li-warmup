"""Mock Playwright classes for MOCK_MODE testing.

Implements the same API surface as Playwright's Page, BrowserContext,
Browser, Mouse, and Locator — with simulated delays and fake data.

Special test triggers (by URL state set via account_name):
- "logged-out" in account name → simulates logged-out state
- "error-test" in account name → raises during execution
"""
import asyncio
import logging
import random
from typing import Any

logger = logging.getLogger(__name__)


class MockMouse:
    """Simulates Playwright Mouse with small delays."""

    async def move(self, x: float, y: float, **kwargs: Any) -> None:
        steps = kwargs.get("steps", 1)
        await asyncio.sleep(0.02 * max(1, steps // 5))

    async def click(self, x: float, y: float, **kwargs: Any) -> None:
        await asyncio.sleep(random.uniform(0.02, 0.05))

    async def wheel(self, delta_x: float, delta_y: float) -> None:
        await asyncio.sleep(random.uniform(0.02, 0.04))


class MockLocator:
    """Simulates Playwright Locator with fake element data."""

    def __init__(self, selector: str, *, logged_in: bool = True) -> None:
        self._selector = selector
        self._logged_in = logged_in

        # Decide how many fake elements this selector "matches"
        self._count = self._fake_count()

    def _fake_count(self) -> int:
        if not self._logged_in:
            if "username" in self._selector:
                return 1
            return 0

        counts: dict[str, int] = {
            "like": 5,
            "react": 5,
            "button": 8,
            "a[href": 12,
            "profile": 8,
            "global-nav": 1,
            "feed": 6,
            "post": 6,
            "comment": 3,
        }
        for pattern, n in counts.items():
            if pattern in self._selector.lower():
                return n
        return 3

    async def count(self) -> int:
        return self._count

    def nth(self, index: int) -> "MockLocator":
        return MockLocator(self._selector, logged_in=self._logged_in)

    def first(self) -> "MockLocator":
        return MockLocator(self._selector, logged_in=self._logged_in)

    async def click(self, **kwargs: Any) -> None:
        await asyncio.sleep(random.uniform(0.03, 0.06))
        logger.debug("MockLocator.click(%s)", self._selector)

    async def hover(self, **kwargs: Any) -> None:
        await asyncio.sleep(random.uniform(0.02, 0.04))

    async def scroll_into_view_if_needed(self, **kwargs: Any) -> None:
        await asyncio.sleep(random.uniform(0.02, 0.04))

    async def bounding_box(self) -> dict[str, float] | None:
        if self._count == 0:
            return None
        return {
            "x": random.uniform(100, 800),
            "y": random.uniform(100, 600),
            "width": random.uniform(50, 200),
            "height": random.uniform(20, 60),
        }

    async def text_content(self) -> str | None:
        return f"Mock text for {self._selector}"

    async def inner_text(self) -> str:
        return f"Mock inner text for {self._selector}"

    async def get_attribute(self, name: str) -> str | None:
        if name == "href":
            return "https://www.linkedin.com/in/mock-user/"
        return None

    async def is_visible(self) -> bool:
        return self._count > 0

    async def wait_for(self, **kwargs: Any) -> None:
        await asyncio.sleep(0.1)


class MockContext:
    """Simulates Playwright BrowserContext."""

    def __init__(self, *, logged_in: bool = True) -> None:
        self._logged_in = logged_in
        self.pages: list["MockPage"] = [MockPage(context=self, logged_in=logged_in)]

    async def cookies(self, url: str = "") -> list[dict[str, Any]]:
        if self._logged_in:
            return [
                {"name": "li_at", "value": "mock-session-token-abc123", "domain": ".linkedin.com"},
                {"name": "JSESSIONID", "value": "ajax:mock123", "domain": ".linkedin.com"},
            ]
        return [
            {"name": "bcookie", "value": "mock-bcookie", "domain": ".linkedin.com"},
        ]

    async def new_page(self) -> "MockPage":
        page = MockPage(context=self, logged_in=self._logged_in)
        self.pages.append(page)
        return page


class MockPage:
    """Simulates Playwright Page with navigation and element queries."""

    def __init__(self, *, context: MockContext, logged_in: bool = True) -> None:
        self.context = context
        self._logged_in = logged_in
        self.url: str = "about:blank"
        self.mouse = MockMouse()
        self._default_timeout = 30000

    def set_default_timeout(self, timeout: int) -> None:
        self._default_timeout = timeout

    async def goto(self, url: str, **kwargs: Any) -> None:
        await asyncio.sleep(random.uniform(0.3, 0.7))
        if not self._logged_in and "feed" in url:
            # Simulate redirect to login page
            self.url = "https://www.linkedin.com/login"
            logger.debug("MockPage.goto → redirected to /login (logged out)")
        else:
            self.url = url
            logger.debug("MockPage.goto(%s)", url)

    def locator(self, selector: str) -> MockLocator:
        return MockLocator(selector, logged_in=self._logged_in)

    async def query_selector(self, selector: str) -> MockLocator | None:
        loc = MockLocator(selector, logged_in=self._logged_in)
        if await loc.count() > 0:
            return loc
        return None

    async def query_selector_all(self, selector: str) -> list[MockLocator]:
        loc = MockLocator(selector, logged_in=self._logged_in)
        count = await loc.count()
        return [MockLocator(selector, logged_in=self._logged_in) for _ in range(count)]

    async def evaluate(self, expression: str, arg: Any = None) -> Any:
        await asyncio.sleep(0.01)
        # Common evaluations used in scrolling
        if "scrollHeight" in expression:
            return 5000
        if "innerHeight" in expression:
            return 900
        if "scrollY" in expression or "pageYOffset" in expression:
            return random.randint(0, 3000)
        return None

    async def wait_for_timeout(self, timeout: float) -> None:
        await asyncio.sleep(timeout / 1000)

    async def wait_for_selector(self, selector: str, **kwargs: Any) -> MockLocator | None:
        await asyncio.sleep(random.uniform(0.1, 0.3))
        return await self.query_selector(selector)

    async def wait_for_load_state(self, state: str = "load", **kwargs: Any) -> None:
        await asyncio.sleep(random.uniform(0.1, 0.3))

    async def go_back(self, **kwargs: Any) -> None:
        await asyncio.sleep(random.uniform(0.3, 0.6))
        self.url = "https://www.linkedin.com/feed/"
        logger.debug("MockPage.go_back() -> feed")

    async def screenshot(self, **kwargs: Any) -> bytes:
        return b"mock-screenshot-png-data"

    @property
    def keyboard(self) -> "MockKeyboard":
        return MockKeyboard()

    async def close(self) -> None:
        pass


class MockKeyboard:
    """Simulates Playwright Keyboard."""

    async def press(self, key: str) -> None:
        await asyncio.sleep(random.uniform(0.02, 0.05))

    async def type(self, text: str, delay: float = 0) -> None:
        await asyncio.sleep(len(text) * max(delay / 1000, 0.02))


class MockBrowser:
    """Simulates Playwright Browser connected via CDP."""

    def __init__(self, *, logged_in: bool = True) -> None:
        self._context = MockContext(logged_in=logged_in)
        self.contexts: list[MockContext] = [self._context]

    async def close(self) -> None:
        pass

    @property
    def is_connected(self) -> bool:
        return True
