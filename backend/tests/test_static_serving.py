"""Single-origin mode: serve a built frontend at / alongside the /api routes."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from tests.helpers import ALICE


def _make_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head><title>Ajaia Docs</title></head>"
        '<body><div id="root">frontend shell</div>'
        '<script src="/assets/app.js"></script></body></html>',
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text("console.log('frontend asset');", encoding="utf-8")
    return dist


def test_frontend_dist_is_served_at_root_while_the_api_still_works(
    app_factory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dist = _make_dist(tmp_path)
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    app = app_factory()
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert root.headers["content-type"].startswith("text/html")
        assert "frontend shell" in root.text
        assert "/assets/app.js" in root.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "frontend asset" in asset.text

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        documents = client.get("/api/documents", headers=ALICE)
        assert documents.status_code == 200
        assert documents.json() == {"owned": [], "shared": []}

        created = client.post(
            "/api/documents", headers=ALICE, json={"title": "API still wins", "content": "<p>x</p>"}
        )
        assert created.status_code == 201, created.text

        # Unknown API paths stay on the API side and do not silently return index.html.
        unknown_api = client.get("/api/does-not-exist")
        assert unknown_api.status_code == 404
        assert "frontend shell" not in unknown_api.text

        missing_asset = client.get("/assets/missing.js")
        assert missing_asset.status_code == 404


def test_frontend_dist_unset_keeps_the_api_only_behavior(
    app_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FRONTEND_DIST", raising=False)
    app = app_factory()
    with TestClient(app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").status_code == 200


def test_empty_frontend_dist_is_treated_as_unset(
    app_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRONTEND_DIST", "   ")
    app = app_factory()
    with TestClient(app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").status_code == 200


def test_missing_frontend_dist_fails_with_a_clear_error(
    app_factory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing = tmp_path / "does-not-exist"
    monkeypatch.setenv("FRONTEND_DIST", str(missing))
    with pytest.raises(RuntimeError, match="FRONTEND_DIST"):
        app_factory()


def test_frontend_dist_pointing_at_a_file_fails_with_a_clear_error(
    app_factory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    not_a_directory = tmp_path / "index.html"
    not_a_directory.write_text("<html></html>", encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST", str(not_a_directory))
    with pytest.raises(RuntimeError, match="not a directory"):
        app_factory()


def test_frontend_dist_without_index_html_fails_with_a_clear_error(
    app_factory, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty_dir = tmp_path / "empty-dist"
    empty_dir.mkdir()
    monkeypatch.setenv("FRONTEND_DIST", str(empty_dir))
    with pytest.raises(RuntimeError, match="index.html"):
        app_factory()


def test_settings_read_frontend_dist_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRONTEND_DIST", " /srv/app/frontend/dist ")
    assert Settings.from_env().frontend_dist == "/srv/app/frontend/dist"
    monkeypatch.setenv("FRONTEND_DIST", "")
    assert Settings.from_env().frontend_dist is None
    monkeypatch.delenv("FRONTEND_DIST", raising=False)
    assert Settings.from_env().frontend_dist is None
