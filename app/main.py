from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.components.approvals.router import router as approvals_router
from app.components.audit.router import router as audit_router
from app.components.branches.router import router as branches_router
from app.components.documents.router import router as documents_router
from app.components.invoices.router import router as invoices_router
from app.components.users.router import router as users_router
from app.components.vendors.router import router as vendors_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import RequestIdMiddleware, configure_logging
from app.health import router as health_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    yield


def create_app() -> FastAPI:
    get_settings()  # fail fast on missing/invalid env config
    app = FastAPI(title="PharmaFin AI Copilot API", version="0.1.0", lifespan=lifespan)

    app.add_middleware(RequestIdMiddleware)
    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(branches_router, prefix="/api/v1")
    app.include_router(vendors_router, prefix="/api/v1")
    app.include_router(approvals_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    app.include_router(invoices_router, prefix="/api/v1")

    return app


app = create_app()
