"""Integration tests for invoice upload + the OCR worker pipeline.

Uses a fake OCR engine (monkeypatched), not real PaddleOCR: real OCR is verified manually (see
CLAUDE.md/README) since it needs actual model weights and takes real time to load/run. These
tests exercise the actual DB writes, confidence gating, and audit trail the pipeline produces
given a known OCR result.
"""
from __future__ import annotations

import uuid

from app.components.invoices import service as invoices_service
from app.core.ocr import OcrLine, OcrPage
from tests.conftest import login


class _FakeOcrEngine:
    def __init__(self, pages: list[OcrPage]) -> None:
        self._pages = pages

    def run(self, file_path: str) -> list[OcrPage]:
        return self._pages


async def _upload(client, headers) -> dict:
    resp = await client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("invoice.txt", b"dummy invoice bytes", "text/plain")},
    )
    return resp


async def test_upload_creates_captured_invoice(client):
    headers = await login(client, "ap_exec@pharmafin.dev")
    resp = await _upload(client, headers)

    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "captured"
    assert uuid.UUID(body["id"])
    assert uuid.UUID(body["document_id"])


async def test_upload_requires_branch_scoped_role(client):
    headers = await login(client, "fin_mgr@pharmafin.dev")  # cross-branch role
    resp = await _upload(client, headers)
    assert resp.status_code == 403


async def test_upload_not_visible_to_other_branch(client, db_session):
    from sqlalchemy import select

    from app.components.branches.models import Branch
    from app.components.users.models import Role, User, UserRole

    ap_headers = await login(client, "ap_exec@pharmafin.dev")
    resp = await _upload(client, ap_headers)
    invoice_id = resp.json()["id"]

    branch_ids = (
        await db_session.execute(select(Branch.id).order_by(Branch.code))
    ).scalars().all()
    other_branch_id = branch_ids[1]
    role_id = (
        await db_session.execute(select(Role.id).where(Role.code == "AP_EXEC"))
    ).scalar_one()

    import bcrypt

    other_user = User(
        email=f"other-invoice-branch-{uuid.uuid4()}@pharmafin.dev",
        password_hash=bcrypt.hashpw(b"Other@123", bcrypt.gensalt()).decode(),
        full_name="Other Branch Tester",
    )
    db_session.add(other_user)
    await db_session.flush()
    db_session.add(UserRole(user_id=other_user.id, role_id=role_id, branch_id=other_branch_id))
    await db_session.flush()

    other_headers = await login(client, other_user.email, password="Other@123")
    get_resp = await client.get(f"/api/v1/invoices/{invoice_id}", headers=other_headers)
    assert get_resp.status_code == 404


async def test_process_invoice_ocr_populates_fields_and_verifies(client, db_session, monkeypatch):
    headers = await login(client, "ap_exec@pharmafin.dev")
    resp = await _upload(client, headers)
    invoice_id = uuid.UUID(resp.json()["id"])

    fake_pages = [
        OcrPage(
            lines=[
                OcrLine(text="Invoice No: INV-9001", confidence=0.96),
                OcrLine(text="Grand Total: 500.00", confidence=0.93),
            ],
            raw={"rec_texts": ["Invoice No: INV-9001", "Grand Total: 500.00"], "rec_scores": [0.96, 0.93]},
        )
    ]
    monkeypatch.setattr(invoices_service, "get_ocr_engine", lambda: _FakeOcrEngine(fake_pages))

    # Passes db_session explicitly: process_invoice_ocr's default path opens its own session
    # against the production engine, which cannot see this test's uncommitted upload -- see
    # the docstring on _run_ocr_extraction.
    await invoices_service.process_invoice_ocr(invoice_id, db=db_session)

    get_resp = await client.get(f"/api/v1/invoices/{invoice_id}", headers=headers)
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert body["status"] == "verified"
    assert body["invoice_no"] == "INV-9001"
    assert body["grand_total"] == 500.0


async def test_process_invoice_ocr_routes_low_confidence_to_review(client, db_session, monkeypatch):
    headers = await login(client, "ap_exec@pharmafin.dev")
    resp = await _upload(client, headers)
    invoice_id = uuid.UUID(resp.json()["id"])

    fake_pages = [
        OcrPage(
            lines=[OcrLine(text="some unrelated scan noise", confidence=0.4)],
            raw={"rec_texts": ["some unrelated scan noise"], "rec_scores": [0.4]},
        )
    ]
    monkeypatch.setattr(invoices_service, "get_ocr_engine", lambda: _FakeOcrEngine(fake_pages))

    await invoices_service.process_invoice_ocr(invoice_id, db=db_session)

    get_resp = await client.get(f"/api/v1/invoices/{invoice_id}", headers=headers)
    body = get_resp.json()
    assert body["status"] == "review"
    assert body["invoice_no"] is None


async def test_process_invoice_ocr_extracts_best_effort_line_items(client, db_session, monkeypatch):
    headers = await login(client, "ap_exec@pharmafin.dev")
    resp = await _upload(client, headers)
    invoice_id = uuid.UUID(resp.json()["id"])

    fake_pages = [
        OcrPage(
            lines=[
                OcrLine(text="Invoice No: INV-9002", confidence=0.95),
                OcrLine(text="Grand Total: 255.00", confidence=0.94),
                OcrLine(text="Paracetamol 500mg 10 25.50 255.00", confidence=0.88),
            ],
            raw={},
        )
    ]
    monkeypatch.setattr(invoices_service, "get_ocr_engine", lambda: _FakeOcrEngine(fake_pages))

    await invoices_service.process_invoice_ocr(invoice_id, db=db_session)

    get_resp = await client.get(f"/api/v1/invoices/{invoice_id}", headers=headers)
    body = get_resp.json()
    assert len(body["lines"]) == 1
    assert body["lines"][0]["product_name"] == "Paracetamol 500mg"
    assert body["lines"][0]["confidence"] < 0.85
