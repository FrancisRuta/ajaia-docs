"""Pytest fixtures: every test gets its own temporary SQLite database file."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    """An isolated per-test SQLite file - never the development database."""
    db_file = tmp_path / "ajaia-test.db"
    assert db_file.parent == tmp_path
    return f"sqlite:///{db_file}"


@pytest.fixture
def app_factory(db_url: str) -> Callable[[], FastAPI]:
    """Factory for app instances that all share the test's database file."""

    def _create_app() -> FastAPI:
        return create_app(database_url=db_url)

    return _create_app


@pytest.fixture
def app(app_factory: Callable[[], FastAPI]) -> FastAPI:
    return app_factory()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """TestClient with the app lifespan started (tables created, users seeded)."""
    with TestClient(app) as test_client:
        yield test_client
