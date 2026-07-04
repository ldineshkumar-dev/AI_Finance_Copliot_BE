from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class InvoiceLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_name: str | None
    qty: float | None
    rate: float | None
    line_total: float | None
    confidence: float | None


class InvoiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    branch_id: uuid.UUID
    document_id: uuid.UUID
    vendor_id: uuid.UUID | None
    invoice_no: str | None
    invoice_date: date | None
    grand_total: float | None
    status: str
    confidence: dict | None
    lines: list[InvoiceLineRead]
    created_at: datetime
    updated_at: datetime


class InvoiceUploadResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    status: str
