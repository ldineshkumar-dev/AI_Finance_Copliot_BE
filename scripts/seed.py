"""Seeds one demo user per role and a few demo vendors.

Branches and roles are reference data seeded by the Alembic migration itself (see
migrations/versions/..._core_rbac_tables.py) since every environment needs them to function --
this script only adds environment-specific demo/dev data on top: user accounts (which need
bcrypt hashing) and demo vendors.

Usage: python scripts/seed.py
Safe to re-run: users/vendors are only created if not already present. Requires migrations to
have been applied first (alembic upgrade head).
"""
import asyncio
import sys
from pathlib import Path

import asyncpg
import bcrypt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings  # noqa: E402

ROLE_CODES = ["ADMIN", "AP_EXEC", "FIN_MGR", "BR_ACCT", "PROC", "OPS_MGR", "SALES", "CFO"]

# Dev-only password for every seeded user. Never used outside local/demo seeding.
DEV_PASSWORD = "PharmaFin@123"

DEMO_VENDORS = [
    ("Medico Pharma Distributors", "manufacturer"),
    ("Sun Pharma C&F", "c_and_f_agent"),
    ("Apex Logistics", "logistics"),
]


async def run(dsn: str | None = None) -> None:
    """dsn defaults to settings.database_url; tests pass settings.test_database_url instead so
    the test suite can self-provision its seed data rather than requiring a manual step first.
    """
    dsn = dsn or get_settings().database_url
    conn = await asyncpg.connect(dsn=dsn)
    try:
        branches = await conn.fetch("SELECT id, code FROM branches ORDER BY code")
        if not branches:
            raise RuntimeError(
                "No branches found -- run `alembic upgrade head` first "
                "(branches/roles are seeded by the migration, not this script)."
            )
        primary_branch = branches[0]

        password_hash = bcrypt.hashpw(DEV_PASSWORD.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

        for code in ROLE_CODES:
            role = await conn.fetchrow(
                "SELECT id, is_cross_branch FROM roles WHERE code = $1", code
            )
            email = f"{code.lower()}@pharmafin.dev"

            user = await conn.fetchrow("SELECT id FROM users WHERE email = $1", email)
            if user is None:
                user = await conn.fetchrow(
                    """
                    INSERT INTO users (email, password_hash, full_name)
                    VALUES ($1, $2, $3)
                    RETURNING id
                    """,
                    email,
                    password_hash,
                    f"{code.title()} Demo User",
                )

            branch_id = None if role["is_cross_branch"] else primary_branch["id"]
            await conn.execute(
                """
                INSERT INTO user_roles (user_id, role_id, branch_id)
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id, role_id, branch_id) DO NOTHING
                """,
                user["id"],
                role["id"],
                branch_id,
            )

        vendor_count = await conn.fetchval("SELECT count(*) FROM vendors")
        if vendor_count == 0:
            for (name, category), branch in zip(DEMO_VENDORS, branches):
                await conn.execute(
                    """
                    INSERT INTO vendors (branch_id, legal_name, category, status)
                    VALUES ($1, $2, $3, 'active')
                    """,
                    branch["id"],
                    name,
                    category,
                )

        print(f"Seed complete: {len(branches)} branches, {len(ROLE_CODES)} role users.")
        print(f"Login with any <role>@pharmafin.dev / {DEV_PASSWORD}")
        print("e.g. admin@pharmafin.dev / " + DEV_PASSWORD)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(run())
