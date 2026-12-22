"""Health, seeded users, error shape and CORS."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import SEED_USERS


def test_health_is_public(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_users_returns_seeded_users_without_auth(client: TestClient) -> None:
    response = client.get("/api/users")
    assert response.status_code == 200
    users = response.json()
    assert users == SEED_USERS
    assert [user["id"] for user in users] == [1, 2, 3]
    assert all(isinstance(user["id"], int) for user in users)


def test_seeding_is_idempotent_across_app_instances(app_factory) -> None:
    for _ in range(2):
        with TestClient(app_factory()) as test_client:
            assert test_client.get("/api/users").json() == SEED_USERS


def test_unknown_route_uses_detail_error_shape(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)


def test_validation_errors_are_summarized_into_a_detail_string(client: TestClient) -> None:
    response = client.post(
        "/api/documents", headers={"X-User-Id": "1"}, json={"title": "x" * 201}
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert "Title" in body["detail"]


def test_cors_preflight_allows_frontend_origin(client: TestClient) -> None:
    response = client.options(
        "/api/documents",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "X-User-Id, Content-Type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    allowed_headers = response.headers["access-control-allow-headers"].lower()
    assert "x-user-id" in allowed_headers
    assert "content-type" in allowed_headers
    allowed_methods = response.headers["access-control-allow-methods"]
    for method in ("GET", "POST", "PATCH", "DELETE", "OPTIONS"):
        assert method in allowed_methods


def test_cors_header_on_actual_response_and_disallowed_origin(client: TestClient) -> None:
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    blocked = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in blocked.headers


def test_allowed_origins_can_be_overridden(db_url: str) -> None:
    app = create_app(database_url=db_url, allowed_origins=["https://docs.example.com"])
    with TestClient(app) as test_client:
        allowed = test_client.get(
            "/api/health", headers={"Origin": "https://docs.example.com"}
        )
        assert allowed.headers.get("access-control-allow-origin") == "https://docs.example.com"
        default_origin = test_client.get(
            "/api/health", headers={"Origin": "http://localhost:5173"}
        )
        assert "access-control-allow-origin" not in default_origin.headers
