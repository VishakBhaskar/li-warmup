import pytest

from worker.mock_browser import MockBrowser, MockPage, MockContext, MockMouse, MockLocator

pytestmark = pytest.mark.asyncio


async def test_mock_page_goto():
    page = MockBrowser(logged_in=True).contexts[0].pages[0]
    await page.goto("https://www.linkedin.com/feed/")
    assert page.url == "https://www.linkedin.com/feed/"


async def test_mock_page_logged_in():
    browser = MockBrowser(logged_in=True)
    page = browser.contexts[0].pages[0]

    await page.goto("https://www.linkedin.com/feed/")
    assert "/feed" in page.url

    nav = await page.query_selector("#global-nav")
    assert nav is not None

    cookies = await page.context.cookies("https://www.linkedin.com")
    names = [c["name"] for c in cookies]
    assert "li_at" in names


async def test_mock_page_logged_out():
    browser = MockBrowser(logged_in=False)
    page = browser.contexts[0].pages[0]

    await page.goto("https://www.linkedin.com/feed/")
    assert "/login" in page.url

    nav = await page.query_selector("#global-nav")
    assert nav is None

    username = await page.query_selector("input#username")
    assert username is not None

    cookies = await page.context.cookies("https://www.linkedin.com")
    names = [c["name"] for c in cookies]
    assert "li_at" not in names


async def test_mock_locator_counts():
    page = MockBrowser(logged_in=True).contexts[0].pages[0]

    likes = page.locator('button[aria-label*="like"]')
    assert await likes.count() == 5

    profiles = page.locator('a[href*="/in/"]')
    assert await profiles.count() == 12  # matches "a[href" pattern


async def test_mock_mouse_operations():
    page = MockBrowser(logged_in=True).contexts[0].pages[0]
    # These should all complete without error
    await page.mouse.wheel(0, 300)
    await page.mouse.move(400, 300)
    await page.mouse.click(400, 300)
