"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from filevault import __version__
from filevault.api.routes import admin, auth, files, health, shares
from filevault.config import Settings, get_settings
from filevault.container import Container
from filevault.errors import AppError, RateLimitedError
from filevault.logging import configure_logging, request_id_var
from filevault.middleware import ObservabilityMiddleware
from filevault.ratelimit import RateLimiter
from filevault.storage import StorageBackend

log = logging.getLogger("filevault.access")


def _error(
    status: int, code: str, message: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    body = {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": request_id_var.get(),
        }
    }
    return JSONResponse(body, status_code=status)


def mount_ui(app: FastAPI) -> None:
    """Serve the bundled single-page web UI at ``/ui`` (and redirect ``/`` to it)."""
    static_dir = Path(__file__).parent / "web" / "static"
    app.mount("/ui", StaticFiles(directory=static_dir, html=True), name="ui")

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/ui/", status_code=307)


def create_app(settings: Settings | None = None, storage: StorageBackend | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    container = Container.build(settings, storage)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.database_url.startswith("sqlite") and settings.environment == "production":
            log.warning("running production on SQLite; use PostgreSQL for multi-writer deployments")
        log.info("filevault started", extra={"version": __version__})
        yield
        container.db.dispose()

    docs = settings.docs_enabled
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="Encrypted file storage with versioning, sharing and quotas.",
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    app.state.container = container
    app.state.auth_limiter = RateLimiter(settings.auth_rate_limit_per_minute)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-Request-ID", "Content-Disposition", "ETag"],
        )

    app.add_middleware(ObservabilityMiddleware)

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        response = _error(exc.status_code, exc.code, exc.message, exc.details)
        if isinstance(exc, RateLimitedError):
            response.headers["Retry-After"] = str(exc.retry_after)
        if exc.status_code == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        return response

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return _error(422, "validation_error", "request validation failed", {"errors": errors})

    @app.exception_handler(StarletteHTTPException)
    async def handle_http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", exc_info=exc)
        return _error(500, "internal_error", "an unexpected error occurred")

    if settings.ui_enabled:
        mount_ui(app)

    app.include_router(health.router)
    prefix = "/api/v1"
    app.include_router(auth.router, prefix=prefix)
    app.include_router(files.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(shares.router, prefix=prefix)
    # Convenience alias so share URLs (/s/<token>) download directly.
    app.add_api_route(
        "/s/{token}", shares.public_download, methods=["GET"], include_in_schema=False
    )
    return app
