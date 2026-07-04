from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


async def ping(ctx: dict[str, Any]) -> dict:
    """Trivial proof-of-life job. Real pipeline jobs (OCR -> extraction -> validation -> ...,
    Prophet retrains, etc.) slot into this same worker process from Milestone 1 onward -- this
    task exists only to prove the Redis-queue -> worker -> result seam works end to end.
    """
    return {"pong": True, "at": datetime.now(timezone.utc).isoformat()}
