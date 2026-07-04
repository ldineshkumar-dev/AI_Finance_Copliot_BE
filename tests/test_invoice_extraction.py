"""Pure-function tests for invoice header/line extraction from OCR output.

No real PaddleOCR, no DB -- fast and deterministic, exercising the heuristic parser directly
against fabricated OCR line data (OcrLine/OcrPage). Real OCR integration is verified manually
(see CLAUDE.md/README) since it needs actual model weights and sample document images.
"""
from __future__ import annotations

from app.components.invoices.service import extract_invoice_fields
from app.core.ocr import OcrLine, OcrPage


def _page(*lines: tuple[str, float]) -> OcrPage:
    return OcrPage(lines=[OcrLine(text=t, confidence=c) for t, c in lines], raw={})


def test_extracts_invoice_number_from_labeled_line():
    pages = [_page(("Invoice No: INV-2026-001", 0.97), ("Some other text", 0.9))]
    result = extract_invoice_fields(pages)
    assert result.invoice_no.value == "INV-2026-001"
    assert result.invoice_no.confidence == 0.97


def test_extracts_invoice_number_from_next_line_when_label_alone():
    pages = [_page(("Invoice Number", 0.95), ("INV-777", 0.88))]
    result = extract_invoice_fields(pages)
    assert result.invoice_no.value == "INV-777"
    assert result.invoice_no.confidence == 0.88


def test_extracts_invoice_number_when_ocr_drops_leading_character():
    # A common real-OCR artifact: the text-detection box clips the first pixel or two of a
    # capitalized word, so "Invoice No" is recognized as "nvoice No". Discovered via manual
    # verification against real PaddleOCR output, not fabricated for this test.
    pages = [_page(("nvoice No: INV-2026-777", 0.97))]
    result = extract_invoice_fields(pages)
    assert result.invoice_no.value == "INV-2026-777"
    assert result.invoice_no.confidence == 0.97


def test_missing_invoice_number_has_zero_confidence():
    pages = [_page(("Random unrelated text", 0.99))]
    result = extract_invoice_fields(pages)
    assert result.invoice_no.value is None
    assert result.invoice_no.confidence == 0.0


def test_extracts_grand_total_with_currency_and_commas():
    pages = [_page(("Grand Total: Rs. 45,231.50", 0.92))]
    result = extract_invoice_fields(pages)
    assert result.grand_total.value == "45231.50"
    assert result.grand_total.confidence == 0.92


def test_extracts_invoice_date_dd_mm_yyyy():
    pages = [_page(("Invoice Date: 15/03/2026", 0.9))]
    result = extract_invoice_fields(pages)
    assert result.invoice_date.value == "2026-03-15"
    assert result.invoice_date.confidence == 0.9


def test_extracts_vendor_gstin_anywhere_in_text():
    pages = [_page(("Seller GSTIN 27AAAPL1234C1ZV", 0.93), ("more text", 0.5))]
    result = extract_invoice_fields(pages)
    assert result.vendor_gstin.value == "27AAAPL1234C1ZV"
    assert result.vendor_gstin.confidence == 0.93


def test_extracts_best_effort_line_items():
    pages = [_page(("Paracetamol 500mg 10 25.50 255.00", 0.85))]
    result = extract_invoice_fields(pages)
    assert len(result.lines) == 1
    assert result.lines[0]["product_name"] == "Paracetamol 500mg"
    assert result.lines[0]["qty"] == "10"
    assert result.lines[0]["rate"] == "25.50"
    assert result.lines[0]["line_total"] == "255.00"
    # Line-item confidence is always capped below the default threshold -- unlike header
    # fields, structural correctness here isn't verified, only OCR text recognition is.
    assert result.lines[0]["confidence"] < 0.85


def test_high_confidence_header_gates_to_verified():
    pages = [_page(("Invoice No: INV-2026-050", 0.95), ("Grand Total: 1000.00", 0.94))]
    result = extract_invoice_fields(pages)
    assert result.gate_status(threshold=0.85) == "verified"


def test_low_confidence_header_gates_to_review():
    pages = [_page(("Invoice No: INV-2026-050", 0.5), ("Grand Total: 1000.00", 0.94))]
    result = extract_invoice_fields(pages)
    assert result.gate_status(threshold=0.85) == "review"


def test_missing_required_field_gates_to_review():
    pages = [_page(("Invoice No: INV-2026-050", 0.95), ("no total on this invoice", 0.9))]
    result = extract_invoice_fields(pages)
    assert result.gate_status(threshold=0.85) == "review"
