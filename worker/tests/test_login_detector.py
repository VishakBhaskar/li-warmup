import pytest

from worker.linkedin_detector import LoginDetector
from worker.mock_browser import MockBrowser

pytestmark = pytest.mark.asyncio

detector = LoginDetector()


async def test_detect_logged_in():
    page = MockBrowser(logged_in=True).contexts[0].pages[0]
    result = await detector.check_login_status(page)
    assert result["logged_in"] is True
    assert result["method"] in ("dom", "cookie", "url_fallback")


async def test_detect_logged_out():
    page = MockBrowser(logged_in=False).contexts[0].pages[0]
    result = await detector.check_login_status(page)
    assert result["logged_in"] is False
    assert result["method"] in ("url", "dom", "cookie")
