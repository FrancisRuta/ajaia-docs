"""Configuration helpers: environment parsing and database URL handling."""
from __future__ import annotations

from app.config import Settings, normalize_database_url
from app.database import build_engine


def test_postgres_urls_are_normalized_to_the_psycopg_driver() -> None:
    assert (
        normalize_database_url("postgres://user:pw@host:5432/db")
        == "postgresql+psycopg://user:pw@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql://user:pw@host:5432/db")
        == "postgresql+psycopg://user:pw@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pw@host:5432/db")
        == "postgresql+psycopg://user:pw@host:5432/db"
    )
    assert normalize_database_url("  sqlite:///./some.db  ") == "sqlite:///./some.db"


def test_postgres_engine_uses_psycopg_without_connecting() -> None:
    engine = build_engine("postgres://user:pw@localhost:5432/ajaia")
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
    finally:
        engine.dispose()


def test_settings_defaults(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    settings = Settings.from_env()
    assert settings.database_url == "sqlite:///./ajaia.db"
    assert settings.allowed_origins == ("http://localhost:5173",)


def test_settings_read_and_split_environment(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    monkeypatch.setenv("ALLOWED_ORIGINS", " https://a.example , https://b.example ,")
    settings = Settings.from_env()
    assert settings.database_url == "postgres://u:p@h/db"
    assert settings.allowed_origins == ("https://a.example", "https://b.example")
