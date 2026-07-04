from __future__ import annotations

import uuid

from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.approvals import service as approvals_service
from app.components.audit import service as audit_service
from app.components.vendors.models import Vendor
from app.components.vendors.schema import VendorCreate
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.schema import Page
from app.core.scope import ScopeContext, apply_branch_scope

ENTITY_TYPE = "vendor"
# Who decides a vendor onboarding approval. A real approval_rules-driven matrix (amount/vendor
# category/branch) is Milestone 1 scope (INV-11/VEN-01); this increment hardcodes one level.
APPROVER_ROLE = "FIN_MGR"


def _snapshot(vendor: Vendor) -> dict:
    return {"status": vendor.status, "legal_name": vendor.legal_name, "gstin": vendor.gstin}


async def create_vendor(db: AsyncSession, *, payload: VendorCreate, scope: ScopeContext) -> Vendor:
    if scope.is_cross_branch or not scope.branch_ids:
        # Cross-branch roles (FIN_MGR/ADMIN/CFO) have no single "own branch" to default a new
        # vendor to -- this increment only supports the branch-scoped creator path (AP_EXEC,
        # PROC, BR_ACCT), matching the PRD's "Procurement Executive: vendor onboarding".
        raise ForbiddenError("A branch-scoped role is required to create a vendor")

    vendor = Vendor(
        branch_id=scope.branch_ids[0],
        created_by=scope.user_id,
        status="draft",
        **payload.model_dump(),
    )
    db.add(vendor)
    await db.flush()

    await audit_service.write_audit(
        db,
        actor_id=scope.user_id,
        action="create",
        entity_type=ENTITY_TYPE,
        entity_id=vendor.id,
        branch_id=vendor.branch_id,
        after=_snapshot(vendor),
    )
    return vendor


async def get_vendor(db: AsyncSession, *, vendor_id: uuid.UUID, scope: ScopeContext) -> Vendor:
    stmt = apply_branch_scope(select(Vendor).where(Vendor.id == vendor_id), Vendor, scope)
    vendor = (await db.execute(stmt)).scalar_one_or_none()
    if vendor is None:
        raise NotFoundError("Vendor not found")
    return vendor


async def list_vendors(
    db: AsyncSession,
    *,
    scope: ScopeContext,
    status_filter: str | None,
    query: str | None,
    page: int,
    page_size: int,
) -> Page[Vendor]:
    stmt = apply_branch_scope(select(Vendor), Vendor, scope)

    if status_filter:
        stmt = stmt.where(Vendor.status == status_filter)
    if query:
        # pg_trgm's similarity operator -- fuzzy match, backed by the gin trigram index on
        # legal_name (the gin_trgm_ops index on Vendor.legal_name).
        stmt = stmt.where(Vendor.legal_name.op("%")(query))

    total = (await db.execute(select(sa_func.count()).select_from(stmt.subquery()))).scalar_one()

    stmt = stmt.order_by(Vendor.legal_name).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).scalars().all()

    return Page(items=rows, total=total, page=page, page_size=page_size)


async def submit_vendor(db: AsyncSession, *, vendor_id: uuid.UUID, scope: ScopeContext) -> Vendor:
    vendor = await get_vendor(db, vendor_id=vendor_id, scope=scope)
    if vendor.status != "draft":
        raise ConflictError(f"Vendor is {vendor.status}, expected draft")

    before = _snapshot(vendor)
    vendor.status = "pending_approval"
    await db.flush()

    await approvals_service.create_pending_approval(
        db,
        branch_id=vendor.branch_id,
        entity_type=ENTITY_TYPE,
        entity_id=vendor.id,
        approver_role=APPROVER_ROLE,
        created_by=scope.user_id,
    )
    await audit_service.write_audit(
        db,
        actor_id=scope.user_id,
        action="submit",
        entity_type=ENTITY_TYPE,
        entity_id=vendor.id,
        branch_id=vendor.branch_id,
        before=before,
        after=_snapshot(vendor),
    )
    # trg_vendors_updated_at (a DB trigger, not the ORM) is authoritative for updated_at on
    # UPDATE -- refresh so the response reflects the value Postgres actually set.
    await db.refresh(vendor)
    return vendor


async def _decide_vendor(
    db: AsyncSession,
    *,
    vendor_id: uuid.UUID,
    scope: ScopeContext,
    approve: bool,
    comment: str | None,
) -> Vendor:
    vendor = await get_vendor(db, vendor_id=vendor_id, scope=scope)
    if vendor.status != "pending_approval":
        raise ConflictError(f"Vendor is {vendor.status}, expected pending_approval")

    approval = await approvals_service.get_pending_approval(
        db, entity_type=ENTITY_TYPE, entity_id=vendor.id
    )
    if approval is None:
        raise NotFoundError("No pending approval found for this vendor")

    before = _snapshot(vendor)
    # approvals_service.decide is the reusable maker-checker guard: blocks self-approval and
    # requires the decider hold approval.approver_role -- vendors.service does not duplicate
    # that check itself.
    await approvals_service.decide(
        db,
        approval,
        decided_by=scope.user_id,
        maker_id=vendor.created_by,
        scope=scope,
        approve=approve,
        comment=comment,
    )
    vendor.status = "active" if approve else "rejected"
    await db.flush()

    await audit_service.write_audit(
        db,
        actor_id=scope.user_id,
        action="approve" if approve else "reject",
        entity_type=ENTITY_TYPE,
        entity_id=vendor.id,
        branch_id=vendor.branch_id,
        before=before,
        after=_snapshot(vendor),
        reason=comment,
    )
    await db.refresh(vendor)
    return vendor


async def approve_vendor(
    db: AsyncSession, *, vendor_id: uuid.UUID, scope: ScopeContext, comment: str | None = None
) -> Vendor:
    return await _decide_vendor(db, vendor_id=vendor_id, scope=scope, approve=True, comment=comment)


async def reject_vendor(
    db: AsyncSession, *, vendor_id: uuid.UUID, scope: ScopeContext, comment: str | None = None
) -> Vendor:
    return await _decide_vendor(db, vendor_id=vendor_id, scope=scope, approve=False, comment=comment)
