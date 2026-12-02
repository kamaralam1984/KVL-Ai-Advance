"""KVL AI CALL API application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.auth import CSRF_HEADER
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.core.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger("kvl.app")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.service_name, settings.log_json)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "service_starting",
            extra={"environment": settings.app_env.value, "version": settings.build_version},
        )
        yield
        logger.info("service_stopping")

    prefix = f"/api/{settings.api_version}"
    app = FastAPI(
        title=f"{settings.app_name} API",
        version=settings.build_version,
        lifespan=lifespan,
        docs_url=f"{prefix}/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url=f"{prefix}/openapi.json" if settings.docs_enabled else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", REQUEST_ID_HEADER, CSRF_HEADER],
        expose_headers=[REQUEST_ID_HEADER, "Retry-After"],
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        hsts=settings.is_production_like,
        docs_prefix=prefix if settings.docs_enabled else None,
    )
    # Added last so it is outermost: request IDs cover CORS and error responses.
    app.add_middleware(RequestContextMiddleware)

    register_error_handlers(app)
    app.include_router(api_router, prefix=prefix)
    return app
