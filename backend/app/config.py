"""Environment-driven configuration and shared limits."""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import Iterable

DEFAULT_DATABASE_URL = "sqlite:///./ajaia.db"
DEFAULT_ALLOWED_ORIGINS = ("http://localhost:5173",)

DEFAULT_TITLE = "Untitled document"
MAX_TITLE_LENGTH = 200
MAX_CONTENT_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
# Documents keep at most this many snapshots; the oldest are pruned first.
MAX_VERSIONS_PER_DOCUMENT = 50


def normalize_database_url(url: str) -> str:
    """Return a SQLAlchemy URL; Postgres URLs are routed through psycopg 3."""
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _parse_origins(raw: str) -> tuple[str, ...]:
    origins = tuple(origin.strip() for origin in raw.split(",") if origin.strip())
    return origins or DEFAULT_ALLOWED_ORIGINS


@dataclass(frozen=True)
class Settings:
    database_url: str = DEFAULT_DATABASE_URL
    allowed_origins: tuple[str, ...] = DEFAULT_ALLOWED_ORIGINS
    frontend_dist: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL,
            allowed_origins=_parse_origins(os.getenv("ALLOWED_ORIGINS", "http://localhost:5173")),
            frontend_dist=os.getenv("FRONTEND_DIST", "").strip() or None,
        )

    def with_overrides(
        self,
        *,
        database_url: str | None = None,
        allowed_origins: Iterable[str] | None = None,
        frontend_dist: str | None = None,
    ) -> "Settings":
        changes: dict = {}
        if database_url is not None:
            changes["database_url"] = database_url
        if allowed_origins is not None:
            changes["allowed_origins"] = tuple(allowed_origins)
        if frontend_dist is not None:
            changes["frontend_dist"] = frontend_dist
        return replace(self, **changes)
