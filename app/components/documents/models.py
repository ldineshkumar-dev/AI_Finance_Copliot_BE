from __future__ import annotations

from sqlalchemy import Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, BranchScopedMixin


class Document(BranchScopedMixin, Base):
    """Immutable stored file -- invoices today, receipts/statements reuse this later. The
    actual bytes live on disk via app/core/storage.py; this row is the durable record plus
    whatever OCR produced for it.
    """

    __tablename__ = "documents"
    __table_args__ = (Index("idx_documents_sha256", "sha256"),)

    storage_path: Mapped[str] = mapped_column(String, nullable=False)
    sha256: Mapped[str] = mapped_column(String, nullable=False)
    mime: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False, server_default=text("'upload'"))
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ocr_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
