from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class VendorCreate(BaseModel):
    legal_name: str = Field(min_length=1)
    trade_name: str | None = None
    gstin: str | None = None
    pan: str | None = None
    category: str | None = None
    payment_terms_days: int | None = None
    licence_no: str | None = None
    licence_expiry: date | None = None


class VendorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    branch_id: uuid.UUID
    legal_name: str
    trade_name: str | None
    gstin: str | None
    pan: str | None
    category: str | None
    payment_terms_days: int | None
    status: str
    risk_score: float | None
    gstin_verified_at: datetime | None
    licence_no: str | None
    licence_expiry: date | None
    created_at: datetime
    updated_at: datetime


class VendorApprovalAction(BaseModel):
    comment: str | None = None
