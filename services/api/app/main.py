"""FastAPI entry point: assembles the app; no business logic here (STD-005)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import Settings, load_settings
from app.core import health
from app.core.db import create_engine, create_sessionmaker, verify_account
from app.core.errors import register_error_handlers
from app.core.logging_setup import configure_logging
from app.core.request_context import RequestIdMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.engine = create_engine(app.state.settings)
    app.state.sessionmaker = create_sessionmaker(app.state.engine)
    health.install_drain_signal(app)
    try:
        await verify_account(app.state.engine)
        yield
    finally:
        await app.state.engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    configure_logging()
    app = FastAPI(
        title="MRP API",
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,  # the contract is docs/30-design/openapi.json
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.draining = False
    register_error_handlers(app)
    app.add_middleware(RequestIdMiddleware)
    app.include_router(health.router)
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn app.main:app` builds the app lazily, so importing create_app in tests
    # never requires production configuration.
    if name == "app":
        return create_app()
    raise AttributeError(name)
