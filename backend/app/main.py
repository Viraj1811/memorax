"""FastAPI application factory.

Run with:  uvicorn app.main:create_app --factory --reload
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import build_engine, build_session_factory
from app.services.embeddings import build_embedding_provider
from app.services.llm.factory import build_llm_provider

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    """Build the application. ``settings`` and ``engine`` can be injected for tests."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    owns_engine = engine is None
    db_engine = engine or build_engine(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "application_startup",
            extra={
                "service": settings.app_name,
                "version": settings.app_version,
                "environment": settings.app_env.value,
                "database": settings.safe_database_url,
                "cors_origins": settings.cors_origin_list,
            },
        )
        yield
        if owns_engine:
            db_engine.dispose()
        logger.info("application_shutdown")

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Conflict-aware long-term memory infrastructure for AI agents.",
        lifespan=lifespan,
        docs_url="/api/v1/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/v1/openapi.json" if settings.docs_enabled else None,
    )
    app.state.settings = settings
    app.state.engine = db_engine
    app.state.session_factory = build_session_factory(db_engine)
    app.state.llm_provider = build_llm_provider(settings)
    app.state.embedding_provider = build_embedding_provider(settings)

    # Added first = inner; CORS is added last so it wraps everything, including
    # error responses produced by the request middleware.
    app.add_middleware(
        RequestContextMiddleware,
        max_request_bytes=settings.max_request_bytes,
        rate_limit_per_minute=settings.rate_limit_per_minute,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Bootstrap-Token",
            "X-CSRF-Token",
        ],
        expose_headers=["X-Request-ID"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)
    return app
