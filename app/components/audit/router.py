from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.audit import service
from app.components.audit.schema import AuditEventFilter, AuditEventRead
from app.core.database import get_db
from app.core.dependencies import require_role
from app.core.schema import Page
from app.core.scope import ScopeContext

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=Page[AuditEventRead])
async def list_audit_events(
    entity_type: str | None = Query(default=None),
    entity_id: uuid.UUID | None = Query(default=None),
    actor_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    scope: ScopeContext = Depends(require_role("ADMIN", "FIN_MGR", "CFO")),
    db: AsyncSession = Depends(get_db),
) -> Page[AuditEventRead]:
    filters = AuditEventFilter(entity_type=entity_type, entity_id=entity_id, actor_id=actor_id)
    return await service.list_audit_events(
        db, scope=scope, filters=filters, page=page, page_size=page_size
    )
