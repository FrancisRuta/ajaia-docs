"""FastAPI application factory and the module-level ``app`` used by uvicorn."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator, Iterable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import Settings
from .database import build_engine, build_session_factory, init_db
from .routes import router as api_router

CORS_METHODS = ["GET", "POST", "PATCH", "DELETE", "OPTIONS"]
CORS_HEADERS = ["X-User-Id", "Content-Type"]


async def _validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Collapse FastAPI's default 422 payload into {"detail": "<string>"}."""
    detail = "Invalid request."
    errors = exc.errors()
    if errors:
        first = errors[0]
        message = str(first.get("msg", "Invalid value"))
        if message.startswith("Value error, "):
            message = message[len("Value error, ") :]
        location = ".".join(
            str(part)
            for part in first.get("loc", ())
            if part not in ("body", "query", "path", "header", "cookie")
        )
        detail = f"{location}: {message}" if location else message
    return JSONResponse(status_code=422, content={"detail": detail})


def create_app(
    database_url: str | None = None,
    allowed_origins: Iterable[str] | None = None,
) -> FastAPI:
    """Build an application instance; tests pass an isolated ``database_url``."""
    settings = Settings.from_env().with_overrides(
        database_url=database_url, allowed_origins=allowed_origins
    )
    engine = build_engine(settings.database_url)
    session_factory = build_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        init_db(app.state.engine, app.state.session_factory)
        try:
            yield
        finally:
            app.state.engine.dispose()

    application = FastAPI(
        title="Ajaia Docs API",
        version="1.0.0",
        description="Lightweight collaborative document editor API.",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.engine = engine
    application.state.session_factory = session_factory

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=False,
        allow_methods=CORS_METHODS,
        allow_headers=CORS_HEADERS,
    )
    application.add_exception_handler(RequestValidationError, _validation_exception_handler)
    application.include_router(api_router)
    return application


app = create_app()
