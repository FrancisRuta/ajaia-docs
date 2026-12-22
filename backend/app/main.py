"""FastAPI application factory and the module-level ``app`` used by uvicorn."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Iterable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .database import build_engine, build_session_factory, init_db
from .routes import router as api_router

CORS_METHODS = ["GET", "POST", "PATCH", "DELETE", "OPTIONS"]
CORS_HEADERS = ["X-User-Id", "Content-Type"]


def _resolve_frontend_dist(raw: str) -> Path:
    """Validate FRONTEND_DIST so a bad deployment fails at startup, not on request."""
    path = Path(raw)
    if not path.exists():
        raise RuntimeError(
            f"FRONTEND_DIST is set to '{raw}', but that path does not exist. "
            "Point it at the built frontend directory (for example frontend/dist)."
        )
    if not path.is_dir():
        raise RuntimeError(
            f"FRONTEND_DIST is set to '{raw}', but that path is not a directory. "
            "Point it at the built frontend directory (for example frontend/dist)."
        )
    if not (path / "index.html").is_file():
        raise RuntimeError(
            f"FRONTEND_DIST is set to '{raw}', but it does not contain an index.html file. "
            "Build the frontend first (npm run build) or unset FRONTEND_DIST."
        )
    return path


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
    frontend_dist = (
        _resolve_frontend_dist(settings.frontend_dist)
        if settings.frontend_dist
        else None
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
    if frontend_dist is not None:
        # Mounted after the API router so /api/* routes always win. The SPA uses
        # hash routing, so no history-mode fallback is needed.
        application.mount(
            "/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend"
        )
    return application


app = create_app()
