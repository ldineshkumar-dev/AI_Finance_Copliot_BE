from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.vendors import service
from app.components.vendors.schema import VendorApprovalAction, VendorCreate, VendorRead
from app.core.database import get_db
from app.core.dependencies import require_role
from app.core.schema import Page
from app.core.scope import ScopeContext

router = APIRouter(prefix="/vendors", tags=["vendors"])

_READ_ROLES = ("AP_EXEC", "PROC", "BR_ACCT", "FIN_MGR", "CFO", "ADMIN")
_CREATE_ROLES = ("AP_EXEC", "PROC", "BR_ACCT")
_APPROVE_ROLES = ("FIN_MGR",)


@router.post("", response_model=VendorRead, status_code=status.HTTP_201_CREATED)
async def create_vendor(
    payload: VendorCreate,
    scope: ScopeContext = Depends(require_role(*_CREATE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> VendorRead:
    return await service.create_vendor(db, payload=payload, scope=scope)


@router.get("", response_model=Page[VendorRead])
async def list_vendors(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    scope: ScopeContext = Depends(require_role(*_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> Page[VendorRead]:
    return await service.list_vendors(
        db, scope=scope, status_filter=status_filter, query=q, page=page, page_size=page_size
    )


@router.get("/{vendor_id}", response_model=VendorRead)
async def get_vendor(
    vendor_id: uuid.UUID,
    scope: ScopeContext = Depends(require_role(*_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> VendorRead:
    return await service.get_vendor(db, vendor_id=vendor_id, scope=scope)


@router.post("/{vendor_id}/submit", response_model=VendorRead)
async def submit_vendor(
    vendor_id: uuid.UUID,
    scope: ScopeContext = Depends(require_role(*_CREATE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> VendorRead:
    return await service.submit_vendor(db, vendor_id=vendor_id, scope=scope)


@router.post("/{vendor_id}/approve", response_model=VendorRead)
async def approve_vendor(
    vendor_id: uuid.UUID,
    payload: VendorApprovalAction,
    scope: ScopeContext = Depends(require_role(*_APPROVE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> VendorRead:
    return await service.approve_vendor(db, vendor_id=vendor_id, scope=scope, comment=payload.comment)


@router.post("/{vendor_id}/reject", response_model=VendorRead)
async def reject_vendor(
    vendor_id: uuid.UUID,
    payload: VendorApprovalAction,
    scope: ScopeContext = Depends(require_role(*_APPROVE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> VendorRead:
    return await service.reject_vendor(db, vendor_id=vendor_id, scope=scope, comment=payload.comment)
