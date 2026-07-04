from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.components.invoices import service as invoices_service


async def ping(ctx: dict[str, Any]) -> dict:
    """Trivial proof-of-life job. Real pipeline jobs (OCR -> extraction -> validation -> ...,
    Prophet retrains, etc.) slot into this same worker process from Milestone 1 onward -- this
    task exists only to prove the Redis-queue -> worker -> result seam works end to end.
    """
    return {"pong": True, "at": datetime.now(timezone.utc).isoformat()}


async def process_invoice_ocr(ctx: dict[str, Any], invoice_id: str) -> dict:
    """Enqueued by components/invoices/router.py's upload endpoint (via BackgroundTasks, after
    the upload's own transaction commits). Delegates to the actual pipeline logic in
    components/invoices/service.py, which owns its own DB session since worker jobs run
    outside any FastAPI request.
    """
    await invoices_service.process_invoice_ocr(uuid.UUID(invoice_id))
    return {"invoice_id": invoice_id, "status": "processed"}
