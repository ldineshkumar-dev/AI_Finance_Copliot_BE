from __future__ import annotations

import uuid

from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.audit.models import AuditEvent
from app.components.audit.schema import AuditEventFilter
from app.core.schema import Page
from app.core.scope import ScopeContext


async def write_audit(
    db: AsyncSession,
    *,
    actor_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    branch_id: uuid.UUID | None = None,
    before: dict | None = None,
    after: dict | None = None,
    reason: str | None = None,
    ai_context: dict | None = None,
) -> AuditEvent:
    """The single shared audit hook -- every component's service calls this on every
    create/update/approve/reject/override instead of inserting into audit_events itself.

    Does not commit: the row is flushed into the caller's existing session/transaction so it
    lands atomically with the state change it documents.
    """
    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        branch_id=branch_id,
        before=before,
        after=after,
        reason=reason,
        ai_context=ai_context,
    )
    db.add(event)
    await db.flush()
    return event


async def list_audit_events(
    db: AsyncSession,
    *,
    scope: ScopeContext,
    filters: AuditEventFilter,
    page: int,
    page_size: int,
) -> Page[AuditEvent]:
    stmt = select(AuditEvent)

    # Bespoke scoping rather than core.scope.apply_branch_scope: audit_events.branch_id is
    # nullable (global/system-level events have none), and those should remain visible to
    # everyone -- matching the RLS policy (Alembic revision d79b14da96b5), which allows branch_id IS NULL
    # through unconditionally.
    if not scope.is_cross_branch:
        stmt = stmt.where(
            (AuditEvent.branch_id.in_(scope.branch_ids)) | (AuditEvent.branch_id.is_(None))
        )

    if filters.entity_type:
        stmt = stmt.where(AuditEvent.entity_type == filters.entity_type)
    if filters.entity_id:
        stmt = stmt.where(AuditEvent.entity_id == filters.entity_id)
    if filters.actor_id:
        stmt = stmt.where(AuditEvent.actor_id == filters.actor_id)

    total = (await db.execute(select(sa_func.count()).select_from(stmt.subquery()))).scalar_one()

    stmt = (
        stmt.order_by(AuditEvent.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()

    return Page(items=rows, total=total, page=page, page_size=page_size)
