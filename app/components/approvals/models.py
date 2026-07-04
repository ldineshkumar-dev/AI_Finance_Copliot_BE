from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, BranchScopedMixin


class Approval(BranchScopedMixin, Base):
    """Generic maker-checker record, entity-agnostic by design (entity_type/entity_id) so it
    is reused by vendors today and by invoices/expenses/payments once those components exist,
    rather than each workflow module growing its own approval table.
    """

    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(
            "action IN ('pending', 'approved', 'rejected', 'delegated')",
            name="ck_approvals_action",
        ),
        Index("idx_approvals_entity", "entity_type", "entity_id"),
        Index(
            "idx_approvals_pending",
            "branch_id",
            "action",
            postgresql_where=text("action = 'pending'"),
        ),
    )

    entity_type: Mapped[str] = mapped_column(String, nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    level: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    approver_role: Mapped[str] = mapped_column(String, nullable=False)
    approver_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(String, nullable=False, server_default=text("'pending'"))
    comment: Mapped[str | None] = mapped_column(String, nullable=True)
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
