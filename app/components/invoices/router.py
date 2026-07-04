from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.invoices import service
from app.components.invoices.schema import InvoiceRead, InvoiceUploadResponse
from app.core.database import get_db
from app.core.dependencies import require_role
from app.core.schema import Page
from app.core.scope import ScopeContext

router = APIRouter(prefix="/invoices", tags=["invoices"])

_UPLOAD_ROLES = ("AP_EXEC", "PROC", "BR_ACCT")
_READ_ROLES = ("AP_EXEC", "PROC", "BR_ACCT", "FIN_MGR", "CFO", "ADMIN")


@router.post("/upload", response_model=InvoiceUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_invoice(
    file: UploadFile,
    background_tasks: BackgroundTasks,
    scope: ScopeContext = Depends(require_role(*_UPLOAD_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> InvoiceUploadResponse:
    content = await file.read()
    invoice = await service.upload_invoice(
        db,
        scope=scope,
        filename=file.filename or "upload",
        mime=file.content_type or "application/octet-stream",
        content=content,
    )
    # Enqueued via BackgroundTasks (runs after the response, i.e. after get_db's commit) so the
    # worker never races the upload's own transaction -- see service.enqueue_ocr_job.
    background_tasks.add_task(service.enqueue_ocr_job, invoice.id)
    return InvoiceUploadResponse(id=invoice.id, document_id=invoice.document_id, status=invoice.status)


@router.get("", response_model=Page[InvoiceRead])
async def list_invoices(
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    scope: ScopeContext = Depends(require_role(*_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> Page[InvoiceRead]:
    return await service.list_invoices(
        db, scope=scope, status_filter=status_filter, page=page, page_size=page_size
    )


@router.get("/{invoice_id}", response_model=InvoiceRead)
async def get_invoice(
    invoice_id: uuid.UUID,
    scope: ScopeContext = Depends(require_role(*_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> InvoiceRead:
    return await service.get_invoice(db, invoice_id=invoice_id, scope=scope)
