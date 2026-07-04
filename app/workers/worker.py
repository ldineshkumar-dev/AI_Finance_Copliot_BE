from __future__ import annotations

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.workers.tasks import ping


class WorkerSettings:
    """Run with: arq app.workers.worker.WorkerSettings"""

    functions = [ping]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
