from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date

from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.audit import service as audit_service
from app.components.documents import service as documents_service
from app.components.documents.models import Document
from app.components.invoices.models import Invoice, InvoiceLine
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import ForbiddenError, NotFoundError
from app.core.ocr import OcrPage, get_ocr_engine
from app.core.schema import Page
from app.core.scope import ScopeContext, apply_branch_scope
from app.core.storage import get_storage

ENTITY_TYPE = "invoice"

# --------------------------------------------------------------------------------------------
# Pure extraction logic: OCR lines in, structured header/line fields + per-field confidence out.
# No DB, no PaddleOCR import here -- see tests/test_invoice_extraction.py for direct coverage
# against fabricated OcrPage/OcrLine data.
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ExtractedField:
    value: str | None
    confidence: float


@dataclass
class ExtractedInvoice:
    invoice_no: ExtractedField
    invoice_date: ExtractedField
    grand_total: ExtractedField
    vendor_gstin: ExtractedField
    lines: list[dict] = field(default_factory=list)

    def gate_status(self, *, threshold: float) -> str:
        """Header-only gate: invoice_no and grand_total are the two fields this heuristic can
        extract with real confidence, so only those block verification. Line items are always
        best-effort (see _extract_lines) and never single-handedly gate status in this pass.
        """
        required = (self.invoice_no, self.grand_total)
        if all(f.value is not None and f.confidence >= threshold for f in required):
            return "verified"
        return "review"


_INVOICE_NO_KEYWORDS = ("invoice no", "invoice number", "inv no", "bill no")
_DATE_KEYWORDS = ("invoice date", "date")
_TOTAL_KEYWORDS = ("grand total", "total amount", "amount payable", "total")

_TOKEN_VALUE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-\/]{2,}")
_NUMBER_VALUE_RE = re.compile(r"\d[\d,]*\.?\d*")
_DATE_VALUE_RE = re.compile(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})")
_GSTIN_RE = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]")
_LINE_ITEM_RE = re.compile(
    r"^(?P<name>.+?)\s+(?P<qty>\d+(?:\.\d+)?)\s+(?P<rate>\d+(?:\.\d+)?)\s+(?P<line_total>\d+(?:\.\d+)?)\s*$"
)

# Line items are always capped below this: this heuristic verifies OCR text recognition, not
# whether the row is structurally a real line item, so it must never reach the default
# confidence threshold (0.85) on its own.
_LINE_ITEM_CONFIDENCE_CAP = 0.6


def _find_keyword(lowered: str, kw: str) -> tuple[int, int] | None:
    """Returns (start_index, matched_length), tolerating a single missing leading character --
    a common real-OCR artifact where the text-detection box clips the first pixel or two of a
    capitalized word (e.g. "Invoice No" recognized as "nvoice No"). Confirmed against real
    PaddleOCR output during manual verification, not a hypothetical case.
    """
    idx = lowered.find(kw)
    if idx != -1:
        return idx, len(kw)
    if len(kw) > 3:
        idx = lowered.find(kw[1:])
        if idx != -1:
            return idx, len(kw) - 1
    return None


def _find_labeled_value(lines, keywords, value_re) -> ExtractedField:
    for i, line in enumerate(lines):
        lowered = line.text.lower()
        for kw in keywords:
            found = _find_keyword(lowered, kw)
            if found is None:
                continue
            idx, matched_len = found
            remainder = line.text[idx + matched_len :].lstrip(" :.-\t")
            match = value_re.search(remainder)
            if match:
                return ExtractedField(value=match.group(0), confidence=line.confidence)
            if i + 1 < len(lines):
                next_line = lines[i + 1]
                match = value_re.search(next_line.text.strip())
                if match:
                    return ExtractedField(value=match.group(0), confidence=next_line.confidence)
    return ExtractedField(value=None, confidence=0.0)


def _find_total(lines) -> ExtractedField:
    found = _find_labeled_value(lines, _TOTAL_KEYWORDS, _NUMBER_VALUE_RE)
    if found.value is None:
        return found
    return ExtractedField(value=found.value.replace(",", ""), confidence=found.confidence)


def _find_date(lines) -> ExtractedField:
    found = _find_labeled_value(lines, _DATE_KEYWORDS, _DATE_VALUE_RE)
    if found.value is None:
        return found
    match = _DATE_VALUE_RE.match(found.value)
    day, month, year = match.groups()
    year = f"20{year}" if len(year) == 2 else year
    iso = f"{year}-{int(month):02d}-{int(day):02d}"
    return ExtractedField(value=iso, confidence=found.confidence)


def _find_gstin(lines) -> ExtractedField:
    for line in lines:
        match = _GSTIN_RE.search(line.text)
        if match:
            return ExtractedField(value=match.group(0), confidence=line.confidence)
    return ExtractedField(value=None, confidence=0.0)


def _extract_lines(lines) -> list[dict]:
    items = []
    for line in lines:
        match = _LINE_ITEM_RE.match(line.text.strip())
        if not match:
            continue
        items.append(
            {
                "product_name": match.group("name").strip(),
                "qty": match.group("qty"),
                "rate": match.group("rate"),
                "line_total": match.group("line_total"),
                "confidence": min(line.confidence, _LINE_ITEM_CONFIDENCE_CAP),
            }
        )
    return items


def extract_invoice_fields(pages: list[OcrPage]) -> ExtractedInvoice:
    all_lines = [line for page in pages for line in page.lines]
    return ExtractedInvoice(
        invoice_no=_find_labeled_value(all_lines, _INVOICE_NO_KEYWORDS, _TOKEN_VALUE_RE),
        invoice_date=_find_date(all_lines),
        grand_total=_find_total(all_lines),
        vendor_gstin=_find_gstin(all_lines),
        lines=_extract_lines(all_lines),
    )


# --------------------------------------------------------------------------------------------
# DB-backed service functions
# --------------------------------------------------------------------------------------------


def _snapshot(invoice: Invoice) -> dict:
    return {
        "status": invoice.status,
        "invoice_no": invoice.invoice_no,
        "grand_total": float(invoice.grand_total) if invoice.grand_total is not None else None,
    }


def _parse_decimal(value: str | None) -> float | None:
    return float(value) if value is not None else None


def _parse_iso_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value is not None else None


async def upload_invoice(
    db: AsyncSession, *, scope: ScopeContext, filename: str, mime: str, content: bytes
) -> Invoice:
    if scope.is_cross_branch or not scope.branch_ids:
        # Same rule as vendors.service.create_vendor: cross-branch roles have no single "own
        # branch" to file the invoice under.
        raise ForbiddenError("A branch-scoped role is required to upload an invoice")

    branch_id = scope.branch_ids[0]
    document = await documents_service.create_document(
        db, scope=scope, branch_id=branch_id, filename=filename, mime=mime, content=content
    )

    invoice = Invoice(
        branch_id=branch_id, created_by=scope.user_id, document_id=document.id, status="captured"
    )
    db.add(invoice)
    await db.flush()

    await audit_service.write_audit(
        db,
        actor_id=scope.user_id,
        action="create",
        entity_type=ENTITY_TYPE,
        entity_id=invoice.id,
        branch_id=branch_id,
        after=_snapshot(invoice),
    )
    return invoice


async def get_invoice(db: AsyncSession, *, invoice_id: uuid.UUID, scope: ScopeContext) -> Invoice:
    stmt = apply_branch_scope(select(Invoice).where(Invoice.id == invoice_id), Invoice, scope)
    invoice = (await db.execute(stmt)).scalar_one_or_none()
    if invoice is None:
        raise NotFoundError("Invoice not found")
    return invoice


async def list_invoices(
    db: AsyncSession, *, scope: ScopeContext, status_filter: str | None, page: int, page_size: int
) -> Page[Invoice]:
    stmt = apply_branch_scope(select(Invoice), Invoice, scope)
    if status_filter:
        stmt = stmt.where(Invoice.status == status_filter)

    total = (await db.execute(select(sa_func.count()).select_from(stmt.subquery()))).scalar_one()

    stmt = stmt.order_by(Invoice.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).scalars().all()

    return Page(items=rows, total=total, page=page, page_size=page_size)


async def enqueue_ocr_job(invoice_id: uuid.UUID) -> None:
    """Called from the router via BackgroundTasks (after the response, i.e. after get_db's
    commit) -- never from inside upload_invoice itself, or the worker could query the invoice
    row before the upload's own transaction has committed it.
    """
    settings = get_settings()
    redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await redis.enqueue_job("process_invoice_ocr", str(invoice_id))
    finally:
        await redis.aclose()


async def _run_ocr_extraction(db: AsyncSession, invoice_id: uuid.UUID) -> None:
    """The actual OCR-extraction logic, given an already-open session. Split out from
    process_invoice_ocr so tests can pass in their own SAVEPOINT-scoped session (a separate
    connection -- like the one process_invoice_ocr opens for itself -- can never see another
    transaction's uncommitted rows, which is exactly the session tests write the upload through).
    Does not commit or roll back: the caller owns the transaction boundary.
    """
    invoice = (await db.execute(select(Invoice).where(Invoice.id == invoice_id))).scalar_one()
    document = (
        await db.execute(select(Document).where(Document.id == invoice.document_id))
    ).scalar_one()

    absolute_path = get_storage().absolute_path(document.storage_path)
    pages = get_ocr_engine().run(str(absolute_path))
    extracted = extract_invoice_fields(pages)

    before = _snapshot(invoice)

    invoice.invoice_no = extracted.invoice_no.value
    invoice.invoice_date = _parse_iso_date(extracted.invoice_date.value)
    invoice.grand_total = _parse_decimal(extracted.grand_total.value)
    invoice.confidence = {
        "invoice_no": extracted.invoice_no.confidence,
        "invoice_date": extracted.invoice_date.confidence,
        "grand_total": extracted.grand_total.confidence,
        "vendor_gstin": extracted.vendor_gstin.confidence,
    }
    invoice.status = extracted.gate_status(threshold=get_settings().confidence_threshold)

    for line in extracted.lines:
        db.add(
            InvoiceLine(
                invoice_id=invoice.id,
                product_name=line["product_name"],
                qty=_parse_decimal(line["qty"]),
                rate=_parse_decimal(line["rate"]),
                line_total=_parse_decimal(line["line_total"]),
                confidence=line["confidence"],
            )
        )

    document.ocr_payload = {"pages": [p.raw for p in pages]}

    await audit_service.write_audit(
        db,
        actor_id=None,  # system/worker action -- no human actor
        action="ocr_extract",
        entity_type=ENTITY_TYPE,
        entity_id=invoice.id,
        branch_id=invoice.branch_id,
        before=before,
        after=_snapshot(invoice),
        ai_context={"engine": "paddleocr", "field_confidence": invoice.confidence},
    )


async def process_invoice_ocr(invoice_id: uuid.UUID, *, db: AsyncSession | None = None) -> None:
    """The worker-side job body (app/workers/tasks.py wraps this). Runs outside any FastAPI
    request, so by default it opens and commits/rolls back its own session rather than relying
    on core.database.get_db's request-scoped lifecycle. Tests pass an existing `db` (their
    SAVEPOINT-scoped session) to run the same logic within the same transaction as the data
    they set up.
    """
    if db is not None:
        await _run_ocr_extraction(db, invoice_id)
        return

    async with SessionLocal() as session:
        try:
            await _run_ocr_extraction(session, invoice_id)
            await session.commit()
        except Exception:
            await session.rollback()
            raise
