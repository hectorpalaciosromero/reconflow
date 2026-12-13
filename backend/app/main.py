from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.access import Actor, invoice_access, operator, processing, reviewer
from app.config import get_settings
from app.errors import register_exception_handlers
from app.logging_config import CorrelationIdMiddleware, configure_logging
from app.routers import copilot, decisions, dlq, health, ingest, orders, receipts, reconcile, telegram


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        settings.assert_production_ready()
        yield

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Deterministic 3-way match accounting core and Claim-Check ingestion gateway.",
        lifespan=lifespan,
    )

    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Correlation-ID"],
    )

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(telegram.router)
    app.include_router(orders.router, dependencies=[Depends(reviewer)])
    app.include_router(copilot.router, dependencies=[Depends(invoice_access)])
    app.include_router(ingest.router, dependencies=[Depends(operator)])
    app.include_router(reconcile.router, dependencies=[Depends(processing)])
    app.include_router(decisions.router, dependencies=[Depends(invoice_access)])
    app.include_router(receipts.router, dependencies=[Depends(invoice_access)])
    app.include_router(dlq.router, dependencies=[Depends(processing)])

    @app.get("/api/v1/me")
    def session(actor: Actor = Depends(reviewer)):
        return {"name": actor.name, "role": actor.user.role if actor.user else None,
                "restricted": actor.restricted, "can_receive": actor.user.can_receive if actor.user else True}

    return app


app = create_app()
