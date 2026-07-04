from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict


class BranchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    is_active: bool
