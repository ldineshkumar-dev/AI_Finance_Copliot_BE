"""Shared pytest fixtures.

Runs against a real Postgres (TEST_DATABASE_URL) -- no sqlite/in-memory fallback, since the
schema deliberately uses Postgres-only features (pg_trgm, gen_random_uuid, JSONB, RLS). The
session-scoped `_prepare_test_db` fixture runs `alembic upgrade head` + seed data once per test
run so `pytest` is self-sufficient given just a reachable (empty or already-migrated) test
database -- never point TEST_DATABASE_URL at a database holding real data.

Per-test isolation: each test gets its own SAVEPOINT-backed session (`db_session`) that is
rolled back at teardown, so tests never see each other's writes.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alembic.config import Config  # noqa: E402
from alembic import command as alembic_command  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import _to_asyncpg_url, get_db  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from scripts import seed as seed_script  # noqa: E402

_settings = get_settings()
_test_dsn = _settings.test_database_url or _settings.database_url
_test_async_url, _test_connect_args = _to_asyncpg_url(_test_dsn)
_REPO_ROOT = Path(__file__).resolve().parent.parent
_ALEMBIC_INI = _REPO_ROOT / "alembic.ini"


def _alembic_upgrade_head(dsn: str) -> None:
    """Runs synchronously (alembic's command API is sync, and migrations/env.py does its own
    asyncio.run() internally) -- must be called via asyncio.to_thread from async fixtures so
    that inner asyncio.run() doesn't collide with pytest-asyncio's already-running event loop.
    """
    os.environ["ALEMBIC_DATABASE_URL"] = dsn
    try:
        alembic_command.upgrade(Config(str(_ALEMBIC_INI)), "head")
    finally:
        os.environ.pop("ALEMBIC_DATABASE_URL", None)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _prepare_test_db():
    await asyncio.to_thread(_alembic_upgrade_head, _test_dsn)
    await seed_script.run(dsn=_test_dsn)


@pytest_asyncio.fixture
async def db_session():
    # A fresh engine per test, not a module-level singleton: pytest-asyncio hands each test
    # function its own event loop, and an asyncpg connection pool is bound to whichever loop was
    # running when it was created -- reusing one engine across tests intermittently raised
    # "another operation is in progress" / "Event loop is closed" once the pool's connections
    # were opened under a since-closed loop from an earlier test.
    engine = create_async_engine(_test_async_url, connect_args=_test_connect_args, future=True)
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with engine.connect() as conn:
            trans = await conn.begin()
            session = session_factory(bind=conn, join_transaction_mode="create_savepoint")
            try:
                yield session
            finally:
                await session.close()
                await trans.rollback()
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def anon_client():
    """A client with no DB dependency override -- only safe for endpoints that never depend
    on get_db (e.g. plain GET /health).
    """
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def client(db_session):
    async def _override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=fastapi_app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield ac
    finally:
        fastapi_app.dependency_overrides.clear()


async def login(client: AsyncClient, email: str, password: str = "PharmaFin@123") -> dict[str, str]:
    """Test helper: logs in and returns an Authorization header ready to spread into a request."""
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    resp.raise_for_status()
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
