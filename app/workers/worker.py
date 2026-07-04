from __future__ import annotations

from arq.connections import RedisSettings

# Registers every component's models module on Base.metadata -- without this, a worker task
# whose own import chain only reaches some components can hit NoReferencedTableError the first
# time SQLAlchemy configures its mappers (a FK pointing at a table nothing here ever imported).
# See app/core/model_registry.py's docstring.
from app.core import model_registry  # noqa: F401
from app.core.config import get_settings
from app.workers.tasks import ping, process_invoice_ocr


class WorkerSettings:
    """Run with: arq app.workers.worker.WorkerSettings"""

    functions = [ping, process_invoice_ocr]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
