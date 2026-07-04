from __future__ import annotations

import logging
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings


def configure_logging() -> None:
    settings = get_settings()
    logging.basicConfig(format="%(message)s", level=settings.log_level)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.log_level)
        ),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


class RequestIdMiddleware:
    """Binds an x-request-id (incoming or generated) to structlog's contextvars for the
    duration of the request, so every log line emitted while handling it carries the same id,
    and echoes it back on the response for client-side correlation.

    Deliberately a plain ASGI middleware, NOT starlette.middleware.base.BaseHTTPMiddleware:
    BaseHTTPMiddleware runs the downstream call_next() in its own internal task, which is a
    well-documented source of races with request-scoped resources -- in our case, the per-
    request DB session from core/database.py:get_db intermittently collided with itself
    ("another operation is in progress") under BaseHTTPMiddleware. A pure ASGI middleware runs
    in the same task as the rest of the request and has no such issue.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        req_id = Headers(scope=scope).get("x-request-id", str(uuid.uuid4()))

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).append("x-request-id", req_id)
            await send(message)

        structlog.contextvars.bind_contextvars(request_id=req_id)
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
