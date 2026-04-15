"""Shared fixtures for backend tests.

Uses a real PostgreSQL test database (linkedin_warmup_test) running in Docker.
"""
import asyncio
import selectors
import sys
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app.main import app
from app.models import Account, WarmupJob, ActionLog, Notification, Setting, User  # noqa: F401
from app.services.auth import create_access_token, hash_password

TEST_DATABASE_URL = (
    "postgresql+psycopg://postgres:postgres@localhost:5433/linkedin_warmup_test?connect_timeout=3"
)

test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestSessionLocal = async_sessionmaker(
    bind=test_engine, class_=AsyncSession, expire_on_commit=False,
)


@pytest.fixture(scope="session")
def event_loop_policy():
    """Use SelectorEventLoop on Windows for psycopg async compatibility."""
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database():
    """Create all tables before tests, drop after."""
    try:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    except OperationalError:
        pytest.skip(
            "Backend tests require PostgreSQL at localhost:5433/linkedin_warmup_test",
            allow_module_level=True,
        )
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def clean_tables():
    """Truncate all tables between tests for isolation."""
    yield
    async with TestSessionLocal() as session:
        for table in reversed(Base.metadata.sorted_tables):
            await session.execute(table.delete())
        await session.commit()


async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
    async with TestSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


app.dependency_overrides[get_db] = _override_get_db

# Also patch AsyncSessionLocal in modules that create their own sessions
# (scheduler, worker_ws) to use the test DB.
import app.services.scheduler as _sched_mod
import app.services.scheduler_runtime as _sched_runtime_mod
import app.api.worker_ws as _ws_mod
import app.api.worker_ws_runtime as _ws_runtime_mod
import app.api.dashboard_ws_runtime as _dashboard_ws_runtime_mod
_sched_mod.AsyncSessionLocal = TestSessionLocal
_sched_runtime_mod.AsyncSessionLocal = TestSessionLocal
_ws_mod.AsyncSessionLocal = TestSessionLocal
_ws_runtime_mod.AsyncSessionLocal = TestSessionLocal
_dashboard_ws_runtime_mod.AsyncSessionLocal = TestSessionLocal


@pytest_asyncio.fixture
async def admin_user(db: AsyncSession) -> User:
    user = User(
        email="admin@example.com",
        password_hash=hash_password("password123"),
        name="Admin",
        role="admin",
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await db.commit()
    await db.refresh(user)
    return user


@pytest_asyncio.fixture
async def auth_headers(admin_user: User) -> dict[str, str]:
    token = create_access_token(
        {"sub": str(admin_user.id), "email": admin_user.email, "role": admin_user.role}
    )
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def client(auth_headers: dict[str, str]) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers=auth_headers,
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    async with TestSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def sample_account(client: AsyncClient) -> dict:
    """Create and return a sample account via the API."""
    resp = await client.post("/api/accounts", json={
        "name": "Test Account",
        "email": "test@example.com",
        "multilogin_profile_id": "mlx-profile-001",
        "multilogin_folder_id": "mlx-folder-001",
    })
    assert resp.status_code == 201
    return resp.json()
