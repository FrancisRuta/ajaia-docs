"""Shared helpers for the backend test-suite."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient

ALICE: dict[str, str] = {"X-User-Id": "1"}
BOB: dict[str, str] = {"X-User-Id": "2"}
CHARLIE: dict[str, str] = {"X-User-Id": "3"}

SEED_USERS = [
    {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"},
    {"id": 2, "email": "bob@ajaia.demo", "name": "Bob"},
    {"id": 3, "email": "charlie@ajaia.demo", "name": "Charlie"},
]

BOB_USER = SEED_USERS[1]
CHARLIE_USER = SEED_USERS[2]


def parse_utc(timestamp: str) -> datetime:
    """Parse a timestamp returned by the API and assert it is UTC ISO-8601."""
    assert isinstance(timestamp, str), timestamp
    assert timestamp.endswith("Z"), timestamp
    parsed = datetime.fromisoformat(timestamp[:-1] + "+00:00")
    assert parsed.utcoffset().total_seconds() == 0
    return parsed


def create_document(client: TestClient, headers: dict[str, str], **payload: Any) -> dict:
    response = client.post("/api/documents", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def share_document(
    client: TestClient,
    headers: dict[str, str],
    doc_id: int,
    email: str = "bob@ajaia.demo",
    permission: str = "read",
) -> dict:
    response = client.post(
        f"/api/documents/{doc_id}/share",
        headers=headers,
        json={"email": email, "permission": permission},
    )
    assert response.status_code == 200, response.text
    return response.json()


def listing(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.get("/api/documents", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()
