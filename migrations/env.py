import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context

# Registers every component's models module on Base.metadata before autogenerate runs -- see
# app/core/model_registry.py's docstring for why this is centralized rather than listed here.
from app.core import model_registry  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, _to_asyncpg_url

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_database_url() -> str:
    """DATABASE_URL from app settings by default; ALEMBIC_DATABASE_URL overrides it when set
    (the test suite points this at TEST_DATABASE_URL instead) -- see tests/conftest.py.
    """
    return os.environ.get("ALEMBIC_DATABASE_URL") or get_settings().database_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    async_url, _ = _to_asyncpg_url(_resolve_database_url())
    context.configure(
        url=async_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Creates its own engine directly from app.core.database's URL/SSL-context builder
    (rather than SQLAlchemy's async_engine_from_config reading alembic.ini) so migrations
    connect to Supabase exactly the same way the app itself does -- including the SSL context
    fix for Supabase's certificate chain (see app/core/database.py:_build_ssl_arg).
    """
    async_url, connect_args = _to_asyncpg_url(_resolve_database_url())
    connectable = create_async_engine(async_url, connect_args=connect_args, poolclass=pool.NullPool)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
