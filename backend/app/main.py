"""FastAPI application factory and the ASGI app used by uvicorn."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import router
from app.config import Settings
from app.db import Database
from app.security import (
    API_KEY_HEADER,
    BodySizeLimitMiddleware,
    SecurityHeadersMiddleware,
    resolve_api_key,
)
from app.service import ScanService

log = logging.getLogger("app")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    db = Database(settings.database_url)
    service = ScanService(db, settings)
    api_key = resolve_api_key(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db.create_all()
        recovered = service.recover_interrupted_scans()
        if recovered:
            log.warning("Marked %d interrupted scan(s) as FAILED", recovered)
        log.info(
            "Inventory: %s | workers: %d | max concurrent scans: %d",
            settings.inventory_path,
            settings.max_workers,
            settings.max_concurrent_scans,
        )
        yield
        service.shutdown()
        db.dispose()

    docs = settings.enable_docs
    app = FastAPI(
        title="Mini Gauntlet API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.state.service = service
    app.state.api_key = api_key

    # Middleware runs outermost-last: headers wrap everything, then size limit, then CORS.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", API_KEY_HEADER],
        )
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(SecurityHeadersMiddleware)
    app.include_router(router)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
