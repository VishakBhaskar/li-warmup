import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api import accounts, dashboard, jobs, notifications
from app.api import worker_ws, dashboard_ws, settings_api, auth, users
from app.config import settings
from app.database import AsyncSessionLocal
from app.models.user import User
from app.services.auth import get_current_user, require_admin, hash_password
from app.services.scheduler import init_scheduler, shutdown_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def _bootstrap_admin() -> None:
    """Create the master admin user from env vars if no users exist."""
    if not settings.ADMIN_EMAIL or not settings.ADMIN_PASSWORD:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(User).limit(1))
            if result.scalars().first() is None:
                logger.warning(
                    "No ADMIN_EMAIL/ADMIN_PASSWORD set and no users exist. "
                    "Set them in .env and restart to create the admin account."
                )
        return

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == settings.ADMIN_EMAIL))
        if result.scalars().first() is not None:
            logger.info("Admin user %s already exists", settings.ADMIN_EMAIL)
            return

        admin = User(
            email=settings.ADMIN_EMAIL,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            name="Admin",
            role="admin",
            is_active=True,
        )
        db.add(admin)
        await db.commit()
        logger.info("Created master admin user: %s", settings.ADMIN_EMAIL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Bootstrapping admin user...")
    await _bootstrap_admin()
    logger.info("Starting scheduler...")
    await init_scheduler()
    yield
    logger.info("Shutting down scheduler...")
    await shutdown_scheduler()


app = FastAPI(
    title="LinkedIn Warmup API",
    redirect_slashes=False,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.monotonic()
    response = await call_next(request)
    elapsed_ms = (time.monotonic() - start) * 1000
    if not request.url.path.startswith("/api/health"):
        logger.info(
            "%s %s %d (%.0fms)",
            request.method, request.url.path, response.status_code, elapsed_ms,
        )
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error"},
    )


# ── Routers ──────────────────────────────────────────────────────

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(accounts.router)
app.include_router(dashboard.router)
app.include_router(jobs.router)
app.include_router(notifications.router)
app.include_router(settings_api.router)
app.include_router(worker_ws.router)
app.include_router(dashboard_ws.router)


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/api/worker/status")
async def worker_status(_user: User = Depends(get_current_user)) -> dict:
    from app.api.worker_ws import worker_manager

    status = worker_manager.get_status()
    if worker_manager.last_heartbeat:
        status["last_heartbeat"] = worker_manager.last_heartbeat.isoformat()
    return status


@app.get("/api/scheduler/status")
async def scheduler_status(_user: User = Depends(require_admin)) -> list[dict]:
    from app.services.scheduler import get_scheduled_jobs
    return get_scheduled_jobs()
