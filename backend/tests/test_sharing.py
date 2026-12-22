"""Sharing: grant, revoke, upsert, listings and permission enforcement."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.models import DocumentShare
from tests.helpers import (
    ALICE,
    BOB,
    BOB_USER,
    CHARLIE,
    CHARLIE_USER,
    create_document,
    listing,
    share_document,
)


def _share_url(doc_id: int) -> str:
    return f"/api/documents/{doc_id}/share"


# --------------------------------------------------------------------------- #
# Granting shares
# --------------------------------------------------------------------------- #


def test_owner_shares_with_read_and_both_sides_see_the_right_shares(
    client: TestClient,
) -> None:
    doc = create_document(client, ALICE, title="Shared plan", content="<p>Body</p>")
    response = client.post(
        _share_url(doc["id"]),
        headers=ALICE,
        json={"email": "bob@ajaia.demo", "permission": "read"},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"shares"}
    assert body["shares"] == [{"user": BOB_USER, "permission": "read"}]

    owner_view = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert owner_view["shares"] == body["shares"]

    recipient_response = client.get(f"/api/documents/{doc['id']}", headers=BOB)
    assert recipient_response.status_code == 200
    recipient = recipient_response.json()
    assert recipient["access"] == "read"
    assert recipient["shares"] == []  # shares are only exposed to the owner
    assert recipient["content"] == "<p>Body</p>"
    assert recipient["title"] == "Shared plan"
    assert recipient["owner"] == {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"}
    assert recipient["id"] == doc["id"]


def test_share_email_lookup_is_case_insensitive_and_normalized(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    response = client.post(
        _share_url(doc["id"]),
        headers=ALICE,
        json={"email": "  BOB@Ajaia.DEMO ", "permission": "write"},
    )
    assert response.status_code == 200
    assert response.json()["shares"] == [{"user": BOB_USER, "permission": "write"}]


def test_share_unknown_email_returns_404(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    response = client.post(
        _share_url(doc["id"]),
        headers=ALICE,
        json={"email": "nobody@ajaia.demo", "permission": "read"},
    )
    assert response.status_code == 404
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert "nobody@ajaia.demo" in body["detail"]
    assert client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()["shares"] == []


@pytest.mark.parametrize("email", ["alice@ajaia.demo", "ALICE@Ajaia.Demo", "  alice@ajaia.demo  "])
def test_share_with_self_returns_400(client: TestClient, email: str) -> None:
    doc = create_document(client, ALICE)
    response = client.post(
        _share_url(doc["id"]),
        headers=ALICE,
        json={"email": email, "permission": "read"},
    )
    assert response.status_code == 400
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()["shares"] == []


def test_resharing_the_same_user_updates_the_permission(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    share_document(client, ALICE, doc["id"], "bob@ajaia.demo", "read")
    for permission in ("write", "read", "write"):
        response = client.post(
            _share_url(doc["id"]),
            headers=ALICE,
            json={"email": "bob@ajaia.demo", "permission": permission},
        )
        assert response.status_code == 200
        assert response.json()["shares"] == [{"user": BOB_USER, "permission": permission}]
        assert listing(client, BOB)["shared"][0]["access"] == permission
        assert client.get(f"/api/documents/{doc['id']}", headers=BOB).json()["access"] == permission


def test_shares_are_sorted_by_user_id(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    share_document(client, ALICE, doc["id"], "charlie@ajaia.demo", "read")
    body = share_document(client, ALICE, doc["id"], "bob@ajaia.demo", "write")
    assert [(s["user"]["id"], s["permission"]) for s in body["shares"]] == [
        (2, "write"),
        (3, "read"),
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "bob@ajaia.demo"},
        {"email": "bob@ajaia.demo", "permission": "admin"},
        {"email": "bob@ajaia.demo", "permission": "READ"},
        {"permission": "read"},
        {"email": "", "permission": "read"},
        {"email": "   ", "permission": "read"},
        {"email": "not-an-email", "permission": "read"},
        {"email": "bob@ajaia.demo", "permission": None},
        {"email": "bob@ajaia.demo", "permission": 123},
        {"email": 123, "permission": "read"},
    ],
)
def test_invalid_share_requests_return_422(client: TestClient, payload: dict) -> None:
    doc = create_document(client, ALICE)
    response = client.post(_share_url(doc["id"]), headers=ALICE, json=payload)
    assert response.status_code == 422, payload
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()["shares"] == []


def test_share_without_a_body_returns_422(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    response = client.post(_share_url(doc["id"]), headers=ALICE)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


# --------------------------------------------------------------------------- #
# Listings
# --------------------------------------------------------------------------- #


def test_owned_and_shared_listings(client: TestClient) -> None:
    alice_doc = create_document(client, ALICE, title="Alice doc")
    bob_doc = create_document(client, BOB, title="Bob doc")
    share_document(client, ALICE, alice_doc["id"], "bob@ajaia.demo", "read")

    alice_listing = listing(client, ALICE)
    assert [d["id"] for d in alice_listing["owned"]] == [alice_doc["id"]]
    assert alice_listing["owned"][0]["access"] == "owner"
    assert alice_listing["shared"] == []

    bob_listing = listing(client, BOB)
    assert [d["id"] for d in bob_listing["owned"]] == [bob_doc["id"]]
    assert [d["id"] for d in bob_listing["shared"]] == [alice_doc["id"]]
    shared = bob_listing["shared"][0]
    assert shared["title"] == "Alice doc"
    assert shared["owner"] == {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"}
    assert shared["access"] == "read"
    assert set(shared) == {"id", "title", "owner", "access", "created_at", "updated_at"}
    assert shared["id"] not in {d["id"] for d in bob_listing["owned"]}

    assert listing(client, CHARLIE) == {"owned": [], "shared": []}


def test_shared_listing_is_sorted_by_updated_at_desc(client: TestClient) -> None:
    doc_one = create_document(client, ALICE, title="first")
    doc_two = create_document(client, ALICE, title="second")
    share_document(client, ALICE, doc_one["id"], "bob@ajaia.demo", "write")
    share_document(client, ALICE, doc_two["id"], "bob@ajaia.demo", "write")
    time.sleep(0.02)
    edited = client.patch(
        f"/api/documents/{doc_one['id']}",
        headers=BOB,
        json={"content": "<p>updated by bob</p>"},
    )
    assert edited.status_code == 200
    bob_listing = listing(client, BOB)
    assert bob_listing["owned"] == []
    assert [d["id"] for d in bob_listing["shared"]] == [doc_one["id"], doc_two["id"]]
    assert [d["access"] for d in bob_listing["shared"]] == ["write", "write"]


# --------------------------------------------------------------------------- #
# Permission enforcement
# --------------------------------------------------------------------------- #


def test_read_share_can_view_but_not_edit_delete_share_or_revoke(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Read only", content="<p>v1</p>")
    share_document(client, ALICE, doc["id"], "bob@ajaia.demo", "read")

    assert client.get(f"/api/documents/{doc['id']}", headers=BOB).status_code == 200

    for payload in ({"content": "<p>hacked</p>"}, {"title": "hacked"}, {"content": "<p>x</p>", "title": "x"}):
        patch = client.patch(f"/api/documents/{doc['id']}", headers=BOB, json=payload)
        assert patch.status_code == 403
        assert set(patch.json()) == {"detail"}
        assert isinstance(patch.json()["detail"], str)

    assert client.delete(f"/api/documents/{doc['id']}", headers=BOB).status_code == 403
    share = client.post(
        _share_url(doc["id"]),
        headers=BOB,
        json={"email": "charlie@ajaia.demo", "permission": "read"},
    )
    assert share.status_code == 403
    assert client.delete(f"/api/documents/{doc['id']}/share/2", headers=BOB).status_code == 403

    unchanged = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert unchanged["title"] == "Read only"
    assert unchanged["content"] == "<p>v1</p>"
    assert unchanged["shares"] == [{"user": BOB_USER, "permission": "read"}]


def test_write_share_can_edit_but_not_delete_share_or_revoke(client: TestClient) -> None:
    doc = create_document(client, ALICE, content="<p>v1</p>")
    share_document(client, ALICE, doc["id"], "bob@ajaia.demo", "write")

    response = client.patch(
        f"/api/documents/{doc['id']}",
        headers=BOB,
        json={"title": "Edited by Bob", "content": "<p onclick='x'>Bob was here</p>"},
    )
    assert response.status_code == 200
    edited = response.json()
    assert edited["access"] == "write"
    assert edited["title"] == "Edited by Bob"
    assert edited["content"] == "<p>Bob was here</p>"
    assert edited["shares"] == []

    owner_view = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert owner_view["title"] == "Edited by Bob"
    assert owner_view["content"] == "<p>Bob was here</p>"
    assert owner_view["shares"] == [{"user": BOB_USER, "permission": "write"}]

    assert client.delete(f"/api/documents/{doc['id']}", headers=BOB).status_code == 403
    assert (
        client.post(
            _share_url(doc["id"]),
            headers=BOB,
            json={"email": "charlie@ajaia.demo", "permission": "read"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/documents/{doc['id']}/share/2", headers=BOB).status_code == 403
    assert client.delete(f"/api/documents/{doc['id']}/share/3", headers=BOB).status_code == 403

    # The owner can still delete the document; recipients lose access.
    assert client.delete(f"/api/documents/{doc['id']}", headers=ALICE).status_code == 204
    assert client.get(f"/api/documents/{doc['id']}", headers=BOB).status_code == 404
    assert listing(client, BOB)["shared"] == []


def test_unrelated_user_gets_404_on_share_and_revoke(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    response = client.post(
        _share_url(doc["id"]),
        headers=BOB,
        json={"email": "charlie@ajaia.demo", "permission": "read"},
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found."}
    revoke = client.delete(f"/api/documents/{doc['id']}/share/2", headers=BOB)
    assert revoke.status_code == 404
    assert revoke.json() == {"detail": "Document not found."}
    missing_doc = client.post(
        "/api/documents/9999/share",
        headers=ALICE,
        json={"email": "bob@ajaia.demo", "permission": "read"},
    )
    assert missing_doc.status_code == 404
    assert client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()["shares"] == []


def test_owner_revokes_a_share(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    share_document(client, ALICE, doc["id"], "bob@ajaia.demo", "read")
    share_document(client, ALICE, doc["id"], "charlie@ajaia.demo", "write")

    response = client.delete(f"/api/documents/{doc['id']}/share/2", headers=ALICE)
    assert response.status_code == 204
    assert response.content == b""

    assert client.get(f"/api/documents/{doc['id']}", headers=BOB).status_code == 404
    assert (
        client.patch(f"/api/documents/{doc['id']}", headers=BOB, json={"title": "x"}).status_code
        == 404
    )
    assert listing(client, BOB)["shared"] == []

    owner_view = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert owner_view["shares"] == [{"user": CHARLIE_USER, "permission": "write"}]

    # Revoking again, or a user who was never shared with, is a 404.
    assert client.delete(f"/api/documents/{doc['id']}/share/2", headers=ALICE).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}/share/99", headers=ALICE).status_code == 404

    # The other recipient keeps write access.
    charlie_edit = client.patch(
        f"/api/documents/{doc['id']}", headers=CHARLIE, json={"title": "Charlie edit"}
    )
    assert charlie_edit.status_code == 200
    assert charlie_edit.json()["access"] == "write"


# --------------------------------------------------------------------------- #
# Database integrity
# --------------------------------------------------------------------------- #


def test_deleting_a_document_cascades_to_its_shares(app, client: TestClient) -> None:
    doc = create_document(client, ALICE)
    share_document(client, ALICE, doc["id"], "bob@ajaia.demo", "write")
    share_document(client, ALICE, doc["id"], "charlie@ajaia.demo", "read")
    assert client.delete(f"/api/documents/{doc['id']}", headers=ALICE).status_code == 204
    with app.state.session_factory() as session:
        remaining = session.scalar(
            select(func.count())
            .select_from(DocumentShare)
            .where(DocumentShare.document_id == doc["id"])
        )
        assert remaining == 0


def test_sqlite_foreign_keys_are_enabled(app) -> None:
    with app.state.engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
