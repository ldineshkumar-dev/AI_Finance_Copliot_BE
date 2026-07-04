from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.audit import service as audit_service
from app.components.documents.models import Document
from app.core.errors import NotFoundError
from app.core.scope import ScopeContext, apply_branch_scope
from app.core.storage import get_storage, sha256_hex

ENTITY_TYPE = "document"


async def create_document(
    db: AsyncSession,
    *,
    scope: ScopeContext,
    branch_id: uuid.UUID,
    filename: str,
    mime: str,
    content: bytes,
    source: str = "upload",
) -> Document:
    storage = get_storage()
    checksum = sha256_hex(content)
    storage_path = storage.save(category="documents", filename=filename, content=content)

    document = Document(
        branch_id=branch_id,
        created_by=scope.user_id,
        storage_path=storage_path,
        sha256=checksum,
        mime=mime,
        source=source,
    )
    db.add(document)
    await db.flush()

    await audit_service.write_audit(
        db,
        actor_id=scope.user_id,
        action="create",
        entity_type=ENTITY_TYPE,
        entity_id=document.id,
        branch_id=document.branch_id,
        after={"storage_path": document.storage_path, "sha256": document.sha256, "mime": document.mime},
    )
    return document


async def get_document(db: AsyncSession, *, document_id: uuid.UUID, scope: ScopeContext) -> Document:
    stmt = apply_branch_scope(select(Document).where(Document.id == document_id), Document, scope)
    document = (await db.execute(stmt)).scalar_one_or_none()
    if document is None:
        raise NotFoundError("Document not found")
    return document


def read_document_bytes(document: Document) -> bytes:
    return get_storage().read(document.storage_path)
