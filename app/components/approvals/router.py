from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.approvals import service
from app.components.approvals.schema import ApprovalRead
from app.core.database import get_db
from app.core.dependencies import get_scope
from app.core.schema import Page
from app.core.scope import ScopeContext

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("", response_model=Page[ApprovalRead])
async def list_pending_approvals(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    scope: ScopeContext = Depends(get_scope),
    db: AsyncSession = Depends(get_db),
) -> Page[ApprovalRead]:
    """The unified pending-approvals inbox for the caller's branch scope (or everything, for
    cross-branch roles). Approving/rejecting a specific approval happens through the owning
    entity's own endpoint (e.g. POST /vendors/{id}/approve), not here -- this component only
    hosts the shared record and decision guard.
    """
    return await service.list_pending(db, scope=scope, page=page, page_size=page_size)
