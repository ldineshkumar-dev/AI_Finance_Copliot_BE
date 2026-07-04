from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base, BranchScopedMixin


class Invoice(BranchScopedMixin, Base):
    """OCR-extraction-only slice of the full invoice pipeline (see CLAUDE.md): header fields
    populated by a deterministic OCR + regex parser, gated into 'review' or 'verified' by
    per-field confidence. Statutory validation, duplicate detection, fraud scoring, and the
    approval chain are later passes -- status only ever reaches 'captured'/'review'/'verified'
    in this one.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("status IN ('captured', 'review', 'verified')", name="ck_invoices_status"),
        Index("idx_invoices_branch", "branch_id"),
        Index("idx_invoices_status", "status"),
        Index("idx_invoices_document", "document_id"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id"), nullable=False
    )
    # Populated once a later pass adds GSTIN/fuzzy vendor matching -- always NULL for now.
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("vendors.id"), nullable=True
    )
    invoice_no: Mapped[str | None] = mapped_column(String, nullable=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    grand_total: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default=text("'captured'"))
    # Per-field confidence from the extraction pass: {"invoice_no": 0.95, "grand_total": 0.9, ...}
    confidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", lazy="selectin"
    )


class InvoiceLine(Base):
    """Best-effort line-item extraction -- product name/qty/rate/total only, no batch/expiry/
    HSN/MRP yet (those need real table-layout detection or LLM extraction, not plain regex on
    unstructured OCR text). `confidence` is always capped well below the verification
    threshold: this heuristic checks OCR text recognition, not whether the row is structurally
    correct, so a line item alone never marks an invoice touchless-verified.
    """

    __tablename__ = "invoice_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    product_name: Mapped[str | None] = mapped_column(String, nullable=True)
    qty: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    rate: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    line_total: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="lines")
