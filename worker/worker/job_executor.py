"""Job executor — orchestrates a full warmup session.

Handles mock/real switching transparently. Action classes work with
both real Playwright pages and MockPage — same method signatures.
"""
import asyncio
import gc
import logging
import time
from datetime import date
from typing import Any

from worker.config import settings
from worker.human_engine import HumanBehaviorEngine
from worker.linkedin_detector import LoginDetector
from worker.actions.scroll import ScrollAction
from worker.actions.like import LikeAction
from worker.actions.view_profile import ViewProfileAction
from worker.ws_client import WorkerWSClient

logger = logging.getLogger(__name__)

detector = LoginDetector()


class JobExecutor:
    """Executes warmup jobs using either real or mock browser/Multilogin."""

    def __init__(self, mlx_client: Any, ws_client: WorkerWSClient) -> None:
        self.mlx = mlx_client
        self.ws = ws_client

    async def execute(self, payload: dict[str, Any]) -> None:
        """Execute a single warmup job dispatched from the cloud."""
        job_id: str = payload["job_id"]
        account_id: str = payload["account_id"]
        profile_id: str = payload["multilogin_profile_id"]
        folder_id: str = payload["multilogin_folder_id"]
        planned_actions: dict[str, Any] | None = payload.get("planned_actions")
        warmup_week: int = payload.get("warmup_week", 1)
        account_name: str = payload.get("account_name", "")
        persona_seed: str = payload.get("persona_seed", account_id)
        session_index: int = payload.get("session_index", 0)

        logger.info(
            ">> Job %s -- account=%s profile=%s week=%d",
            job_id[:8], account_id[:8], profile_id[:8], warmup_week,
        )
        await self.ws.send_job_started(job_id)

        port: int | None = None

        try:
            # 1. Start Multilogin profile
            try:
                port = await self.mlx.start_profile(folder_id, profile_id)
            except Exception as exc:
                await self.ws.send_job_failed(
                    job_id, f"Multilogin start failed: {exc}"
                )
                return

            # Brief wait for browser to fully initialise
            await asyncio.sleep(2)

            # 2. Get browser + page
            page, browser = await self._connect_browser(port, account_name)
            if page is None:
                await self.ws.send_job_failed(
                    job_id, "Failed to connect browser"
                )
                return

            try:
                page.set_default_timeout(30000)

                # 3. Check login status
                login_result = await detector.check_login_status(page)
                logger.info(
                    "Login check: logged_in=%s method=%s detail=%s",
                    login_result["logged_in"],
                    login_result["method"],
                    login_result["detail"],
                )

                if not login_result["logged_in"]:
                    await self.ws.send_account_logged_out(
                        account_id,
                        f"Login check failed ({login_result['method']}): "
                        f"{login_result['detail']}",
                    )
                    await self.ws.send_job_failed(job_id, "Account is logged out")
                    return

                # Notify cloud that account is logged in OK
                await self.ws.send_account_login_ok(account_id)

                # 3b. Handle login_check jobs (verify-login from dashboard)
                if planned_actions and planned_actions.get("job_type") == "login_check":
                    await self.ws.send_job_completed(job_id, {"login_check": True, "logged_in": True})
                    logger.info("Login check job %s completed -- account is logged in", job_id[:8])
                    return

                # 4. Error-test trigger (for testing)
                if "error-test" in account_name.lower():
                    raise RuntimeError(
                        f"Simulated error for test account '{account_name}'"
                    )

                # 5. Initialize human behaviour engine
                today_str = date.today().isoformat()
                engine = HumanBehaviorEngine(persona_seed, today_str, session_index)

                # 6. Run the warmup session
                results = await self._run_session(
                    job_id, account_id, page, engine,
                    planned_actions or {}, warmup_week,
                )

                # 7. Report completed
                await self.ws.send_job_completed(job_id, results)
                logger.info("Job %s completed: %s", job_id[:8], results)

            finally:
                if browser is not None:
                    try:
                        await browser.close()
                    except Exception:
                        pass

        except asyncio.CancelledError:
            await self.ws.send_job_failed(job_id, "Job cancelled (shutdown)")
            raise
        except Exception as exc:
            logger.exception("Job %s failed with unexpected error", job_id[:8])
            await self.ws.send_job_failed(job_id, str(exc))
        finally:
            if port is not None:
                try:
                    await self.mlx.stop_profile(profile_id)
                except Exception as exc:
                    logger.warning("Error stopping profile after job: %s", exc)
            gc.collect()

    # ── Session orchestration ─────────────────────────────────────

    async def _run_session(
        self,
        job_id: str,
        account_id: str,
        page: Any,
        engine: HumanBehaviorEngine,
        planned: dict[str, Any],
        warmup_week: int,
    ) -> dict[str, Any]:
        """Orchestrate a full warmup session with all action types."""
        action_order: list[str] = planned.get("action_order", ["scroll", "idle"])
        target_minutes = planned.get("session_duration_target_minutes", 10)

        # Engine determines actual session length (with variance)
        session_budget_secs = engine.session_duration_minutes(target_minutes) * 60

        # Shuffle action order for this session
        action_order = engine.shuffle_actions(list(action_order))

        results: dict[str, int] = {"scrolls": 0, "likes": 0, "views": 0, "idles": 0}
        session_start = time.monotonic()
        prev_type: str | None = None

        for action_type in action_order:
            # Check time budget
            elapsed = time.monotonic() - session_start
            if elapsed >= session_budget_secs:
                logger.info(
                    "Session time budget exhausted (%.0fs / %.0fs)",
                    elapsed, session_budget_secs,
                )
                break

            # Transition delay between different action types
            if prev_type is not None and action_type != prev_type:
                delay = engine.transition_delay_ms()
                logger.info(
                    "  Transition %s -> %s (%.1fs)",
                    prev_type, action_type, delay / 1000,
                )
                await page.wait_for_timeout(delay)

                # Sometimes move mouse to nav area during transition
                if engine.should_random_mouse_move():
                    rng = engine._action_rng()
                    await page.mouse.move(
                        rng.randint(300, 700), rng.randint(10, 50)
                    )

            prev_type = action_type

            if action_type == "scroll":
                scroll_action = ScrollAction(
                    page, engine, self.ws, job_id, account_id
                )
                passes = planned.get("scrolls", 3)
                done = await scroll_action.execute(passes)
                results["scrolls"] += done

            elif action_type == "like":
                like_action = LikeAction(
                    page, engine, self.ws, job_id, account_id
                )
                target = planned.get("likes", 5)
                done = await like_action.execute(target)
                results["likes"] += done

            elif action_type == "view_profile":
                view_action = ViewProfileAction(
                    page, engine, self.ws, job_id, account_id
                )
                target = planned.get("views", 10)
                done = await view_action.execute(target)
                results["views"] += done

            elif action_type == "idle":
                rng = engine._action_rng()
                idle_ms = rng.randint(10000, 30000)
                logger.info("  Idle for %.1fs", idle_ms / 1000)
                await page.wait_for_timeout(idle_ms)
                results["idles"] += 1

        total_elapsed = time.monotonic() - session_start
        results["session_duration_secs"] = int(total_elapsed)
        return results

    # ── Browser connection ────────────────────────────────────────

    async def _connect_browser(
        self, port: int, account_name: str
    ) -> tuple[Any, Any]:
        if settings.MOCK_MODE:
            return self._connect_mock_browser(account_name)
        return await self._connect_real_browser(port)

    def _connect_mock_browser(
        self, account_name: str
    ) -> tuple[Any, Any]:
        from worker.mock_browser import MockBrowser

        logged_in = "logged-out" not in account_name.lower()
        browser = MockBrowser(logged_in=logged_in)
        context = browser.contexts[0]
        page = context.pages[0]
        logger.info("[MOCK] Browser connected (logged_in=%s)", logged_in)
        return page, browser

    async def _connect_real_browser(
        self, port: int
    ) -> tuple[Any, Any]:
        from playwright.async_api import async_playwright

        pw = await async_playwright().start()
        try:
            browser = await pw.chromium.connect_over_cdp(
                endpoint_url=f"http://127.0.0.1:{port}",
                timeout=15000,
            )
        except Exception as exc:
            await pw.stop()
            raise RuntimeError(f"Playwright CDP connect failed: {exc}") from exc

        if not browser.contexts:
            await browser.close()
            await pw.stop()
            raise RuntimeError("No browser context available")

        # Store pw reference on browser so we can stop it on cleanup
        browser._pw_instance = pw  # type: ignore[attr-defined]

        # Register cleanup: when browser disconnects, stop pw
        browser.on("disconnected", lambda: asyncio.ensure_future(pw.stop()))

        context = browser.contexts[0]
        page = context.pages[0] if context.pages else await context.new_page()
        return page, browser


from worker.job_executor_runtime import *  # noqa: F401,F403,E402
