"""Plain liveness/readiness endpoints. Not a domain component (no model/schema/service of its
own), so it lives directly under app/ rather than app/components/.
"""
from __future__ import annotations

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/worker")
async def health_worker() -> dict:
    """Enqueues the ARQ `ping` task and waits for its result -- proves the worker path (Redis
    queue -> worker process -> result) end to end without building any real pipeline job yet.
    """
    settings = get_settings()
    redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        job = await redis.enqueue_job("ping")
        result = await job.result(timeout=5)
        return {"status": "ok", "worker_result": result}
    finally:
        await redis.aclose()
