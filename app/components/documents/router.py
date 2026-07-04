from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.documents import service
from app.components.documents.schema import DocumentRead
from app.core.database import get_db
from app.core.dependencies import get_scope
from app.core.scope import ScopeContext

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("/{document_id}", response_model=DocumentRead)
async def get_document(
    document_id: uuid.UUID,
    scope: ScopeContext = Depends(get_scope),
    db: AsyncSession = Depends(get_db),
) -> DocumentRead:
    """Documents aren't independently uploadable here -- they're created as a side effect of
    uploading an owning entity (e.g. POST /invoices/upload). This is read-only access to the
    resulting record.
    """
    return await service.get_document(db, document_id=document_id, scope=scope)
