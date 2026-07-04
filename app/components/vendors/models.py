from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, Index, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, BranchScopedMixin


class Vendor(BranchScopedMixin, Base):
    """Reference vertical slice: the four-file (models/schema/service/router) pattern every
    later component copies. Deliberately excludes GSTIN/penny-drop provider calls, bank-account
    versioning, and drug-licence governance -- those land in Milestone 1.
    """

    __tablename__ = "vendors"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'active', 'blocked', 'rejected')",
            name="ck_vendors_status",
        ),
        Index("idx_vendors_branch", "branch_id"),
        Index("idx_vendors_status", "status"),
        Index(
            "idx_vendors_legal_name_trgm",
            "legal_name",
            postgresql_using="gin",
            postgresql_ops={"legal_name": "gin_trgm_ops"},
        ),
        Index(
            "uq_vendors_gstin",
            "gstin",
            unique=True,
            postgresql_where=text("gstin IS NOT NULL"),
        ),
    )

    legal_name: Mapped[str] = mapped_column(String, nullable=False)
    trade_name: Mapped[str | None] = mapped_column(String, nullable=True)
    gstin: Mapped[str | None] = mapped_column(String, nullable=True)
    pan: Mapped[str | None] = mapped_column(String, nullable=True)
    category: Mapped[str | None] = mapped_column(String, nullable=True)
    payment_terms_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default=text("'draft'"))
    risk_score: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    gstin_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    licence_no: Mapped[str | None] = mapped_column(String, nullable=True)
    licence_expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
