from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    branch_id: uuid.UUID
    storage_path: str
    sha256: str
    mime: str
    source: str
    page_count: int | None
    ocr_payload: dict | None
    created_at: datetime
