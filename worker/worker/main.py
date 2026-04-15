"""LinkedIn Warmup Worker — Local entry point.

Connects to the cloud backend via WebSocket, receives job dispatches,
and executes LinkedIn warm-up automation using Multilogin X + Playwright.

Set MOCK_MODE=true to run without Multilogin or a real browser.
"""
import asyncio
import logging
import signal
import sys
from typing import Any

from worker.config import settings
from worker.job_executor import JobExecutor
from worker.ws_client import WorkerWSClient

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("worker")

# ── Globals ───────────────────────────────────────────────────────

_executor: JobExecutor | None = None
_ws: WorkerWSClient | None = None
_shutdown_event = asyncio.Event()
_job_lock = asyncio.Lock()


async def _on_job_received(payload: dict[str, Any]) -> None:
    """Callback invoked by WorkerWSClient when a job message arrives.

    Uses a lock to ensure only one job runs at a time. If a second job
    arrives while one is running, it waits (the dispatcher shouldn't
    send overlapping jobs, but this is a safety net).
    """
    if _executor is None:
        logger.error("Executor not initialized, dropping job")
        return
    if _job_lock.locked():
        logger.warning("Job lock held, queuing job %s", payload.get("job_id", "?")[:8])
    async with _job_lock:
        await _executor.execute(payload)


# ── Main ──────────────────────────────────────────────────────────

async def main() -> None:
    global _executor, _ws

    mode = "MOCK" if settings.MOCK_MODE else "PRODUCTION"
    logger.info("LinkedIn Warmup Worker starting in %s mode", mode)

    # 1. Initialize Multilogin client (real or mock)
    if settings.MOCK_MODE:
        from worker.mock_multilogin import MockMultiloginClient
        mlx: Any = MockMultiloginClient()
    else:
        from worker.multilogin_client import MultiloginClient
        if not settings.MULTILOGIN_EMAIL or not settings.MULTILOGIN_PASSWORD:
            logger.warning(
                "MULTILOGIN_EMAIL / MULTILOGIN_PASSWORD not set — "
                "Multilogin features will fail at runtime"
            )
        mlx = MultiloginClient(settings.MULTILOGIN_EMAIL, settings.MULTILOGIN_PASSWORD)

    # Try signing in (non-fatal in dev)
    try:
        await mlx.signin()
    except Exception as exc:
        logger.warning("Multilogin signin failed (will retry later): %s", exc)

    # 2. Initialize WebSocket client
    _ws = WorkerWSClient(
        cloud_ws_url=settings.CLOUD_WS_URL,
        on_job_received=_on_job_received,
        heartbeat_interval=settings.HEARTBEAT_INTERVAL,
    )

    # 3. Initialize job executor
    _executor = JobExecutor(mlx_client=mlx, ws_client=_ws)

    # 4. Start background tasks
    tasks = [
        asyncio.create_task(_ws.connect(), name="ws-connect"),
        asyncio.create_task(_ws.heartbeat_loop(), name="ws-heartbeat"),
        asyncio.create_task(_wait_for_shutdown(), name="shutdown-wait"),
    ]

    logger.info("Worker ready — waiting for jobs (%s mode)", mode)

    # Wait until shutdown is requested or ws connect exits
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

    # Cancel remaining tasks
    for t in pending:
        t.cancel()
    await asyncio.gather(*pending, return_exceptions=True)

    # Cleanup
    await _ws.close()
    logger.info("Worker stopped")


async def _wait_for_shutdown() -> None:
    """Block until the shutdown event is set."""
    await _shutdown_event.wait()


def _signal_handler() -> None:
    """Handle SIGINT / SIGTERM."""
    logger.info("Shutdown signal received")
    _shutdown_event.set()


def run() -> None:
    """Entry point for ``python -m worker.main``."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Register signal handlers (Unix only)
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _signal_handler)

    try:
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    finally:
        loop.close()


if __name__ == "__main__":
    run()
