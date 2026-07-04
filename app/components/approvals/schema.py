from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    branch_id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    level: int
    approver_role: str
    approver_id: uuid.UUID | None
    action: str
    comment: str | None
    sla_due_at: datetime | None
    acted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ApprovalActionRequest(BaseModel):
    comment: str | None = None
