"""Tests for the Alembic migration graph's end result.

Upgrade/downgrade round-tripping is intentionally NOT exercised here: this suite's
TEST_DATABASE_URL is shared, session-wide schema state (see conftest.py's session-scoped
`_prepare_test_db`), and a downgrade would tear it down out from under every other test in the
run. That round trip (upgrade -> downgrade -> upgrade) is verified manually against a disposable
database instead -- see the verification steps in CLAUDE.md/README.md. What's safe and useful
to assert here, non-destructively, is the shape `alembic upgrade head` actually produces.
"""
from __future__ import annotations

from sqlalchemy import inspect

from app.core.database import _to_asyncpg_url
from tests.conftest import _test_dsn

EXPECTED_TABLES = {
    "branches",
    "roles",
    "users",
    "user_roles",
    "vendors",
    "approvals",
    "audit_events",
    "alembic_version",
}


async def test_alembic_upgrade_head_creates_expected_tables():
    from sqlalchemy.ext.asyncio import create_async_engine

    async_url, connect_args = _to_asyncpg_url(_test_dsn)
    engine = create_async_engine(async_url, connect_args=connect_args)
    try:
        async with engine.connect() as conn:
            tables = await conn.run_sync(lambda sync_conn: set(inspect(sync_conn).get_table_names()))
    finally:
        await engine.dispose()

    assert EXPECTED_TABLES <= tables


async def test_alembic_upgrade_head_seeds_branches_and_roles(db_session):
    from sqlalchemy import select

    from app.components.branches.models import Branch
    from app.components.users.models import Role

    branch_codes = set((await db_session.execute(select(Branch.code))).scalars().all())
    role_codes = set((await db_session.execute(select(Role.code))).scalars().all())

    assert {"HO-CHN", "BR-CBE", "BR-MDU"} <= branch_codes
    assert {"ADMIN", "AP_EXEC", "FIN_MGR", "BR_ACCT", "PROC", "OPS_MGR", "SALES", "CFO"} <= role_codes
