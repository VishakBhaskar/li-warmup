"""Safe block-based job executor."""

import asyncio
import gc
import logging
import time
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from worker.actions.like import LikeAction
from worker.actions.scroll import ScrollAction
from worker.actions.view_profile import ViewProfileAction
from worker.config import settings
from worker.human_engine import HumanBehaviorEngine
from worker.linkedin_detector import LoginDetector
from worker.ws_client import WorkerWSClient

logger = logging.getLogger(__name__)

detector = LoginDetector()

RESULT_KEY_BY_ACTION = {
    "scroll": "scrolls",
    "like": "likes",
    "view_profile": "views",
    "idle": "idles",
}


class SessionInterruptedError(RuntimeError):
    """Raised when LinkedIn checkpoints or logouts interrupt a session."""


class JobExecutor:
    """Executes warmup jobs using either real or mock browser/Multilogin."""

    def __init__(self, mlx_client: Any, ws_client: WorkerWSClient) -> None:
        self.mlx = mlx_client
        self.ws = ws_client

    def _debug_mode(self) -> bool:
        return settings.DEBUG_MODE or settings.LOG_LEVEL.upper() == "DEBUG"

    def _artifact_capture_enabled(self) -> bool:
        return self._debug_mode() and settings.ENABLE_DEBUG_ARTIFACTS

    def _session_debug_context(self, session_id: str) -> dict[str, Any]:
        return {
            "session_id": session_id,
            "mode": "mock" if settings.MOCK_MODE else "normal",
            "mock_mode": settings.MOCK_MODE,
            "debug_mode": self._debug_mode(),
            "artifact_capture_enabled": self._artifact_capture_enabled(),
        }

    async def _emit_runtime_event(
        self,
        job_id: str,
        action_type: str,
        event_type: str,
        status: str,
        message: str,
        *,
        duration_ms: int | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        payload = {
            "action_type": action_type,
            "event_type": event_type,
            "status": status,
            "message": message,
        }
        if duration_ms is not None:
            payload["duration_ms"] = duration_ms
        if detail:
            payload.update(detail)
        await self.ws.send_job_progress(job_id, action_type, payload)

    async def _emit_session_event(
        self,
        job_id: str,
        session_id: str,
        action_type: str,
        event_type: str,
        status: str,
        message: str,
        *,
        duration_ms: int | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        payload = {
            **self._session_debug_context(session_id),
            "session_id": session_id,
        }
        if detail:
            payload.update(detail)
        await self._emit_runtime_event(
            job_id,
            action_type,
            event_type,
            status,
            message,
            duration_ms=duration_ms,
            detail=payload,
        )

    async def _capture_debug_artifact(
        self,
        page: Any,
        job_id: str,
        session_id: str,
        tracker: dict[str, int],
        *,
        label: str,
        reason: str,
        action_type: str = "session",
    ) -> None:
        if not self._artifact_capture_enabled():
            return
        if tracker["captured"] >= max(0, settings.DEBUG_ARTIFACT_MAX_PER_SESSION):
            return

        try:
            content = await page.screenshot()
        except Exception as exc:
            logger.debug("Debug artifact capture skipped: %s", exc)
            return

        if not isinstance(content, (bytes, bytearray)) or not content:
            return

        content_bytes = bytes(content)
        max_bytes = max(1024, settings.DEBUG_SCREENSHOT_MAX_BYTES)
        if len(content_bytes) > max_bytes:
            content_bytes = content_bytes[:max_bytes]

        await self.ws.send_job_artifact(
            job_id,
            artifact_type="screenshot",
            label=label,
            reason=reason,
            content=content_bytes,
            action_type=action_type,
            session_id=session_id,
        )
        tracker["captured"] += 1

    async def execute(self, payload: dict[str, Any]) -> None:
        job_id: str = payload["job_id"]
        account_id: str = payload["account_id"]
        profile_id: str = payload["multilogin_profile_id"]
        folder_id: str = payload["multilogin_folder_id"]
        planned_actions: dict[str, Any] | None = payload.get("planned_actions")
        warmup_week: int = payload.get("warmup_week", 1)
        account_name: str = payload.get("account_name", "")
        persona_seed: str = payload.get("persona_seed", account_id)
        session_index: int = payload.get("session_index", 0)
        runtime_settings: dict[str, Any] = payload.get("runtime_settings", {})
        persona_profile: dict[str, Any] = payload.get("persona_profile") or {}
        session_id = str(uuid4())
        session_started_at = datetime.now(timezone.utc).isoformat()
        job_type = (
            planned_actions.get("job_type")
            if isinstance(planned_actions, dict)
            else None
        ) or "warmup_session"
        artifact_tracker = {"captured": 0}

        logger.info(
            "Job %s account=%s profile=%s week=%d",
            job_id[:8],
            account_id[:8],
            profile_id[:8],
            warmup_week,
        )
        await self.ws.send_job_started(
            job_id,
            account_id=account_id,
            session_id=session_id,
            job_type=str(job_type),
            message="Warmup session started",
        )

        port: int | None = None
        logout_notified = False

        try:
            launch_started_at = time.monotonic()
            await self._emit_session_event(
                job_id,
                session_id,
                "session",
                "browser_launch_start",
                "started",
                "Starting browser profile",
            )
            try:
                port = await self.mlx.start_profile(folder_id, profile_id)
            except Exception as exc:
                await self._emit_session_event(
                    job_id,
                    session_id,
                    "session",
                    "browser_launch_failure",
                    "failed",
                    f"Browser profile start failed: {exc}",
                )
                await self.ws.send_job_failed(
                    job_id,
                    f"Multilogin start failed: {exc}",
                    detail={
                        **self._session_debug_context(session_id),
                        "session_id": session_id,
                    },
                )
                return
            await self._emit_session_event(
                job_id,
                session_id,
                "session",
                "browser_launch_success",
                "success",
                "Browser profile started",
                duration_ms=int((time.monotonic() - launch_started_at) * 1000),
                detail={"port": port},
            )

            await asyncio.sleep(2)

            feed_load_started_at = time.monotonic()
            await self._emit_session_event(
                job_id,
                session_id,
                "feed",
                "feed_load_start",
                "started",
                "Connecting browser and loading LinkedIn feed",
            )
            try:
                page, browser = await self._connect_browser(port, account_name)
            except Exception as exc:
                await self._emit_session_event(
                    job_id,
                    session_id,
                    "feed",
                    "feed_load_failure",
                    "failed",
                    f"Failed to connect browser: {exc}",
                    duration_ms=int((time.monotonic() - feed_load_started_at) * 1000),
                )
                raise
            if page is None:
                await self._emit_session_event(
                    job_id,
                    session_id,
                    "feed",
                    "feed_load_failure",
                    "failed",
                    "Failed to connect browser",
                    duration_ms=int((time.monotonic() - feed_load_started_at) * 1000),
                )
                await self.ws.send_job_failed(
                    job_id,
                    "Failed to connect browser",
                    detail={
                        **self._session_debug_context(session_id),
                        "session_id": session_id,
                    },
                )
                return

            try:
                page.set_default_timeout(30000)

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
                        f"Login check failed ({login_result['method']}): {login_result['detail']}",
                        job_id=job_id,
                        session_id=session_id,
                        event_type="checkpoint_detected",
                    )
                    logout_notified = True
                    await self._capture_debug_artifact(
                        page,
                        job_id,
                        session_id,
                        artifact_tracker,
                        label="Login check failure",
                        reason="checkpoint or logged-out state detected before session start",
                    )
                    await self.ws.send_job_failed(
                        job_id,
                        "Account is logged out",
                        detail={
                            **self._session_debug_context(session_id),
                            "session_id": session_id,
                            "checkpoint_detected": True,
                        },
                    )
                    return

                await self.ws.send_account_login_ok(
                    account_id,
                    job_id=job_id,
                    session_id=session_id,
                )
                await self._emit_session_event(
                    job_id,
                    session_id,
                    "feed",
                    "feed_load_success",
                    "success",
                    "LinkedIn feed is ready",
                    duration_ms=int((time.monotonic() - feed_load_started_at) * 1000),
                )
                await self._capture_debug_artifact(
                    page,
                    job_id,
                    session_id,
                    artifact_tracker,
                    label="Feed ready",
                    reason="captured after LinkedIn feed load",
                    action_type="feed",
                )

                if planned_actions and planned_actions.get("job_type") == "login_check":
                    await self.ws.send_job_completed(
                        job_id,
                        {
                            "login_check": True,
                            "logged_in": True,
                            "session_debug": {
                                **self._session_debug_context(session_id),
                                "session_id": session_id,
                                "outcome": "completed",
                                "started_at": session_started_at,
                                "ended_at": datetime.now(timezone.utc).isoformat(),
                            },
                        },
                    )
                    return

                if "error-test" in account_name.lower():
                    raise RuntimeError(f"Simulated error for test account '{account_name}'")

                today_str = date.today().isoformat()
                engine = HumanBehaviorEngine(
                    persona_seed,
                    today_str,
                    session_index,
                    persona_profile=persona_profile,
                )

                async def navigation_guard() -> None:
                    nonlocal logout_notified
                    status = await detector.check_current_page_status(page)
                    if status["logged_in"]:
                        return
                    detail = f"Session interrupted ({status['method']}): {status['detail']}"
                    if not logout_notified:
                        await self.ws.send_account_logged_out(
                            account_id,
                            detail,
                            job_id=job_id,
                            session_id=session_id,
                            event_type="checkpoint_detected",
                        )
                        await self._capture_debug_artifact(
                            page,
                            job_id,
                            session_id,
                            artifact_tracker,
                            label="Checkpoint detected",
                            reason=detail,
                        )
                        logout_notified = True
                    raise SessionInterruptedError(detail)

                results = await self._run_session(
                    job_id=job_id,
                    account_id=account_id,
                    page=page,
                    engine=engine,
                    planned=planned_actions or {},
                    warmup_week=warmup_week,
                    runtime_settings=runtime_settings,
                    navigation_guard=navigation_guard,
                    session_id=session_id,
                )
                results["session_debug"] = {
                    **self._session_debug_context(session_id),
                    "session_id": session_id,
                    "artifact_count": artifact_tracker["captured"],
                    "outcome": "completed",
                    "started_at": session_started_at,
                    "ended_at": datetime.now(timezone.utc).isoformat(),
                }

                await self.ws.send_job_completed(job_id, results)
                logger.info("Job %s completed: %s", job_id[:8], results)

            finally:
                if browser is not None:
                    try:
                        await browser.close()
                    except Exception:
                        pass

        except asyncio.CancelledError:
            await self.ws.send_job_failed(
                job_id,
                "Job cancelled (shutdown)",
                event_type="session_aborted",
                detail={
                    **self._session_debug_context(session_id),
                    "session_id": session_id,
                },
            )
            raise
        except SessionInterruptedError as exc:
            logger.warning("Job %s interrupted: %s", job_id[:8], exc)
            await self.ws.send_job_failed(
                job_id,
                str(exc),
                event_type="session_aborted",
                detail={
                    **self._session_debug_context(session_id),
                    "session_id": session_id,
                    "checkpoint_detected": True,
                },
            )
        except Exception as exc:
            logger.exception("Job %s failed with unexpected error", job_id[:8])
            if "page" in locals() and page is not None:
                await self._capture_debug_artifact(
                    page,
                    job_id,
                    session_id,
                    artifact_tracker,
                    label="Session failure",
                    reason=str(exc),
                )
            await self.ws.send_job_failed(
                job_id,
                str(exc),
                detail={
                    **self._session_debug_context(session_id),
                    "session_id": session_id,
                },
            )
        finally:
            if port is not None:
                try:
                    await self.mlx.stop_profile(profile_id)
                except Exception as exc:
                    logger.warning("Error stopping profile after job: %s", exc)
            gc.collect()

    async def _run_session(
        self,
        job_id: str,
        account_id: str,
        page: Any,
        engine: HumanBehaviorEngine,
        planned: dict[str, Any],
        warmup_week: int,
        runtime_settings: dict[str, Any],
        navigation_guard: Any,
        session_id: str,
    ) -> dict[str, Any]:
        plan = self._normalize_plan(planned, warmup_week)
        blocks = plan["blocks"]
        max_totals = {key: int(value) for key, value in plan["max_totals"].items()}
        target_minutes = float(plan.get("session_duration_target_minutes", 10))

        configured_timeout = runtime_settings.get("session_timeout_minutes", 45)
        try:
            timeout_minutes = float(configured_timeout)
        except (TypeError, ValueError):
            timeout_minutes = 45.0

        session_budget_secs = min(
            engine.session_duration_minutes(target_minutes),
            max(10.0, timeout_minutes),
        ) * 60

        results: dict[str, Any] = {
            "scrolls": 0,
            "likes": 0,
            "views": 0,
            "idles": 0,
            "planned_blocks": len(blocks),
            "executed_blocks": 0,
            "session_budget_secs": int(session_budget_secs),
        }
        session_start = time.monotonic()
        prev_block_type: str | None = None
        remaining = dict(max_totals)

        for block in blocks:
            elapsed = time.monotonic() - session_start
            if elapsed >= session_budget_secs:
                logger.info(
                    "Session time budget exhausted (%.0fs / %.0fs)",
                    elapsed,
                    session_budget_secs,
                )
                break

            await navigation_guard()

            block_type = str(block.get("block_type", "passive_mid"))
            if prev_block_type is not None and block_type != prev_block_type:
                await page.wait_for_timeout(engine.transition_delay_ms())
                if engine.should_random_mouse_move():
                    x, y = engine.random_mouse_target()
                    await page.mouse.move(x, y)
            prev_block_type = block_type
            await self._emit_session_event(
                job_id,
                session_id,
                "session",
                "session_stage",
                "info",
                f"Running {block_type.replace('_', ' ')} block",
                detail={
                    "block_type": block_type,
                    "block_index": results["executed_blocks"] + 1,
                    "planned_blocks": len(blocks),
                },
            )

            executed_block = False
            for action_spec in block.get("actions", []):
                action_type = str(action_spec.get("type", "idle"))
                planned_count = int(action_spec.get("count", 1))
                allowed_count = min(planned_count, max(0, remaining.get(action_type, 0)))
                if allowed_count <= 0:
                    continue

                done = await self._execute_action(
                    job_id=job_id,
                    account_id=account_id,
                    page=page,
                    engine=engine,
                    action_type=action_type,
                    allowed_count=allowed_count,
                    navigation_guard=navigation_guard,
                )
                remaining[action_type] -= done
                result_key = RESULT_KEY_BY_ACTION[action_type]
                results[result_key] += done
                executed_block = executed_block or done > 0

                elapsed = time.monotonic() - session_start
                if elapsed >= session_budget_secs:
                    break

            if executed_block:
                results["executed_blocks"] += 1

            await navigation_guard()

        results["remaining_max_totals"] = remaining
        results["session_duration_secs"] = int(time.monotonic() - session_start)
        return results

    async def _execute_action(
        self,
        job_id: str,
        account_id: str,
        page: Any,
        engine: HumanBehaviorEngine,
        action_type: str,
        allowed_count: int,
        navigation_guard: Any,
    ) -> int:
        if action_type == "scroll":
            action = ScrollAction(page, engine, self.ws, job_id, account_id)
            return await action.execute(allowed_count)

        if action_type == "like":
            action = LikeAction(page, engine, self.ws, job_id, account_id)
            return await action.execute(allowed_count)

        if action_type == "view_profile":
            action = ViewProfileAction(
                page,
                engine,
                self.ws,
                job_id,
                account_id,
                navigation_guard=navigation_guard,
            )
            return await action.execute(allowed_count)

        if action_type == "idle":
            completed = 0
            for index in range(allowed_count):
                idle_ms = engine.idle_wait_ms()
                logger.info("Idle block %d/%d for %.1fs", index + 1, allowed_count, idle_ms / 1000)
                await page.wait_for_timeout(idle_ms)
                await self.ws.send_job_progress(
                    job_id,
                    "idle",
                    {"idle_index": index + 1, "target": allowed_count, "duration_ms": idle_ms},
                )
                completed += 1
            return completed

        return 0

    def _normalize_plan(self, planned: dict[str, Any], warmup_week: int) -> dict[str, Any]:
        if planned.get("job_type") == "login_check":
            return planned

        blocks = planned.get("blocks")
        max_totals = planned.get("max_totals")
        if isinstance(blocks, list) and isinstance(max_totals, dict):
            return planned

        scrolls = int(planned.get("scrolls", 0))
        views = int(planned.get("views", 0))
        likes = int(planned.get("likes", 0))
        if warmup_week <= 1:
            views = 0
            likes = 0

        idle_count = max(2, 1 + round((scrolls + views + likes) / 2))
        start_scrolls = min(scrolls, 1)
        end_scrolls = 1 if scrolls - start_scrolls > 0 else 0
        remaining_scrolls = max(0, scrolls - start_scrolls - end_scrolls)
        remaining_idles = max(0, idle_count - 2)

        engagement_sequence = []
        for action in planned.get("action_order", []):
            if action in {"like", "view_profile"}:
                engagement_sequence.append(action)
        if not engagement_sequence:
            engagement_sequence = (["view_profile"] * views) + (["like"] * likes)

        blocks = [
            {
                "block_type": "passive_start",
                "actions": [
                    {"type": "scroll", "count": start_scrolls},
                    {"type": "idle", "count": 1},
                ],
            }
        ]
        for action_type in engagement_sequence:
            if action_type == "view_profile" and views <= 0:
                continue
            if action_type == "like" and likes <= 0:
                continue
            blocks.append({"block_type": "engagement", "actions": [{"type": action_type, "count": 1}]})
            if remaining_scrolls > 0 or remaining_idles > 0:
                block_actions = []
                if remaining_scrolls > 0:
                    block_actions.append({"type": "scroll", "count": 1})
                    remaining_scrolls -= 1
                if remaining_idles > 0:
                    block_actions.append({"type": "idle", "count": 1})
                    remaining_idles -= 1
                blocks.append({"block_type": "passive_mid", "actions": block_actions})

        end_actions = []
        if remaining_scrolls + end_scrolls > 0:
            end_actions.append({"type": "scroll", "count": remaining_scrolls + end_scrolls})
        end_actions.append({"type": "idle", "count": remaining_idles + 1})
        blocks.append({"block_type": "passive_end", "actions": end_actions})

        return {
            "version": 1,
            "blocks": blocks,
            "max_totals": {
                "scroll": scrolls,
                "view_profile": views,
                "like": likes,
                "idle": idle_count,
            },
            "session_duration_target_minutes": planned.get("session_duration_target_minutes", 10),
        }

    async def _connect_browser(self, port: int, account_name: str) -> tuple[Any, Any]:
        if settings.MOCK_MODE:
            return self._connect_mock_browser(account_name)
        return await self._connect_real_browser(port)

    def _connect_mock_browser(self, account_name: str) -> tuple[Any, Any]:
        from worker.mock_browser import MockBrowser

        logged_in = "logged-out" not in account_name.lower()
        browser = MockBrowser(logged_in=logged_in)
        context = browser.contexts[0]
        page = context.pages[0]
        logger.info("[MOCK] Browser connected (logged_in=%s)", logged_in)
        return page, browser

    async def _connect_real_browser(self, port: int) -> tuple[Any, Any]:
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

        browser._pw_instance = pw  # type: ignore[attr-defined]
        browser.on("disconnected", lambda: asyncio.ensure_future(pw.stop()))

        context = browser.contexts[0]
        page = context.pages[0] if context.pages else await context.new_page()
        return page, browser


__all__ = ["JobExecutor", "SessionInterruptedError"]
