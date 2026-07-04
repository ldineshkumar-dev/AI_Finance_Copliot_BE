from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.approvals.models import Approval
from app.core.errors import ConflictError, ForbiddenError
from app.core.schema import Page
from app.core.scope import ScopeContext, apply_branch_scope


async def create_pending_approval(
    db: AsyncSession,
    *,
    branch_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    approver_role: str,
    created_by: uuid.UUID,
    level: int = 1,
) -> Approval:
    """Opens a pending maker-checker record for an entity. Called by a workflow component
    (e.g. vendors.service on submit) -- this component owns only the approval record itself,
    never the underlying entity's status transition.
    """
    approval = Approval(
        branch_id=branch_id,
        entity_type=entity_type,
        entity_id=entity_id,
        level=level,
        approver_role=approver_role,
        created_by=created_by,
    )
    db.add(approval)
    await db.flush()
    return approval


async def get_pending_approval(
    db: AsyncSession, *, entity_type: str, entity_id: uuid.UUID
) -> Approval | None:
    result = await db.execute(
        select(Approval)
        .where(
            Approval.entity_type == entity_type,
            Approval.entity_id == entity_id,
            Approval.action == "pending",
        )
        .order_by(Approval.level.desc())
    )
    return result.scalars().first()


async def decide(
    db: AsyncSession,
    approval: Approval,
    *,
    decided_by: uuid.UUID,
    maker_id: uuid.UUID | None,
    scope: ScopeContext,
    approve: bool,
    comment: str | None = None,
) -> Approval:
    """The reusable maker-checker guard: self-approval is always blocked and the decider must
    hold the role the approval was routed to. Callers still own applying the decision's effect
    to the underlying entity's own status (e.g. vendor draft -> active) and to the audit log.
    """
    if approval.action != "pending":
        raise ConflictError(f"Approval is already {approval.action}")
    if maker_id is not None and maker_id == decided_by:
        raise ForbiddenError("A user cannot approve or reject their own submission")
    if not scope.has_role(approval.approver_role):
        raise ForbiddenError(f"Requires role {approval.approver_role} to decide this approval")

    approval.action = "approved" if approve else "rejected"
    approval.approver_id = decided_by
    approval.acted_at = datetime.now(timezone.utc)
    approval.comment = comment
    await db.flush()
    return approval


async def list_pending(
    db: AsyncSession, *, scope: ScopeContext, page: int, page_size: int
) -> Page[Approval]:
    stmt = select(Approval).where(Approval.action == "pending")
    stmt = apply_branch_scope(stmt, Approval, scope)

    total = (await db.execute(select(sa_func.count()).select_from(stmt.subquery()))).scalar_one()

    stmt = stmt.order_by(Approval.created_at.asc()).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).scalars().all()

    return Page(items=rows, total=total, page=page, page_size=page_size)
