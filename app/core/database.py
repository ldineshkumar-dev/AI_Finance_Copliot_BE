"""Shared SQLAlchemy declarative base, async engine/session, and the RLS-GUC helper.

This is infra, not a domain component: every component's models.py imports Base/mixins from
here so all tables map onto one MetaData registry, which is what keeps migrations and ORM
models consistent. There is deliberately no separate `common/` package for this.
"""
from __future__ import annotations

import ssl
import uuid
from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from urllib.parse import parse_qs, urlsplit, urlunsplit

from sqlalchemy import DateTime, ForeignKey, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.sql import func

from app.core.config import get_settings


class Base(DeclarativeBase):
    """The single declarative base every component's models.py inherits from."""


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # No onupdate=func.now() here: every table using this mixin has a `trg_*_updated_at`
    # BEFORE UPDATE trigger (see migrations) that is the authoritative source for this column
    # on update, since it fires regardless of what value the ORM's own UPDATE statement sends.
    # A service that needs the fresh value in the same request after mutating a row must
    # `await db.refresh(entity)` -- see vendors/service.py's submit/approve/reject.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BranchScopedMixin(TimestampMixin):
    """id / branch_id / created_at / created_by / updated_at -- the standard column set every
    domain table in CLAUDE.md carries. Identity/RBAC tables (users, roles, branches,
    user_roles) intentionally do NOT use this mixin -- they are the scoping backbone itself.
    """

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("branches.id"), nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


def _to_asyncpg_url(raw_url: str) -> tuple[str, dict]:
    """Rewrites a plain postgresql:// URL (as Supabase hands it out -- with ?sslmode=require
    and, for pooled connection strings, extras like &pgbouncer=true) into one SQLAlchemy's
    asyncpg dialect accepts.

    SQLAlchemy forwards any query params left on the URL as **kwargs straight into
    asyncpg.connect(), which only understands its own kwarg names (`ssl`, not `sslmode`;
    nothing called `pgbouncer` at all) -- so every libpq-style param must be translated or
    dropped here rather than left on the URL, or connecting raises a TypeError.
    """
    parts = urlsplit(raw_url)
    sslmode = parse_qs(parts.query).get("sslmode", ["require"])[0]
    async_url = urlunsplit(("postgresql+asyncpg", parts.netloc, parts.path, "", parts.fragment))
    connect_args = {"ssl": _build_ssl_arg(sslmode)}
    return async_url, connect_args


def _build_ssl_arg(sslmode: str) -> bool | ssl.SSLContext:
    """Passing a bare `ssl=True` to asyncpg builds a default SSLContext with FULL certificate
    + hostname verification -- effectively sslmode=verify-full, not sslmode=require. That
    mismatch made the app's engine reject Supabase's chain (CERTIFICATE_VERIFY_FAILED) even
    though scripts/seed.py connects fine, because it hands the raw DSN string
    (with ?sslmode=require) straight to asyncpg.connect(), which applies libpq's more lenient
    "encrypt but don't verify" semantics for that mode itself. Build the equivalent context
    explicitly here so both paths behave the same way.
    """
    if sslmode == "disable":
        return False
    if sslmode in ("require", "prefer", "allow"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    return ssl.create_default_context()  # verify-ca / verify-full: full verification


_settings = get_settings()
_async_url, _connect_args = _to_asyncpg_url(_settings.database_url)

engine = create_async_engine(_async_url, connect_args=_connect_args, pool_pre_ping=True, future=True)
SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncIterator[AsyncSession]:
    """One session per request, committed automatically if the request completes without
    raising, rolled back otherwise. Services call `db.flush()` (not commit) when they need a
    generated id or ordering guarantee mid-request; the actual COMMIT happens exactly once,
    here, so routers/services never need to remember to call it themselves.
    """
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def apply_scope_guc(
    session: AsyncSession, *, branch_ids: Sequence[uuid.UUID], is_cross_branch: bool
) -> None:
    """Stamps the caller's branch scope onto the current transaction as Postgres GUCs, via
    set_config(..., is_local=true) rather than `SET LOCAL ... = $1` (SET does not accept bind
    parameters over the extended query protocol; set_config is an ordinary parameterizable
    function that behaves identically).

    This is what the RLS policies (Alembic revision d79b14da96b5) read -- inert today since the API
    connects as the table owner (see that migration's header comment), but wired up now so
    activating them later is a role-provisioning change, not a code change.
    """
    ids_csv = ",".join(str(b) for b in branch_ids)
    await session.execute(
        text(
            "SELECT set_config('app.current_branch_ids', :ids, true), "
            "set_config('app.is_cross_branch', :flag, true)"
        ),
        {"ids": ids_csv, "flag": "true" if is_cross_branch else "false"},
    )
