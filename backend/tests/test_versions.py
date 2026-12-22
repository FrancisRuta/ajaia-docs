"""Document version history: snapshots, access control, restore and retention."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import MAX_VERSIONS_PER_DOCUMENT
from app.models import DocumentVersion, User
from tests.helpers import ALICE, BOB, CHARLIE, create_document, listing, share_document

ALICE_USER = {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"}


def _versions(client: TestClient, headers: dict[str, str], doc_id: int) -> list[dict]:
    response = client.get(f"/api/documents/{doc_id}/versions", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"versions"}
    return body["versions"]


def _version_url(doc_id: int, version_id: int) -> str:
    return f"/api/documents/{doc_id}/versions/{version_id}"


def _restore(client: TestClient, headers: dict[str, str], doc_id: int, version_id: int):
    return client.post(f"{_version_url(doc_id, version_id)}/restore", headers=headers)


# --------------------------------------------------------------------------- #
# Snapshots on create / upload / update
# --------------------------------------------------------------------------- #


def test_create_records_an_initial_snapshot(client: TestClient) -> None:
    doc = create_document(
        client, ALICE, title="Project plan", content="<p>First <strong>draft</strong></p>"
    )
    versions = _versions(client, ALICE, doc["id"])
    assert len(versions) == 1
    version = versions[0]
    assert set(version) == {"id", "document_id", "title", "created_by", "created_at"}
    assert version["document_id"] == doc["id"]
    assert version["title"] == "Project plan"
    assert version["created_by"] == ALICE_USER
    assert version["created_at"].endswith("Z")
    # The list never carries content.
    assert "content" not in version

    detail = client.get(_version_url(doc["id"], version["id"]), headers=ALICE)
    assert detail.status_code == 200
    assert detail.json()["content"] == "<p>First <strong>draft</strong></p>"


def test_upload_records_an_initial_snapshot_owned_by_the_caller(client: TestClient) -> None:
    response = client.post(
        "/api/documents/upload",
        headers=ALICE,
        files={"file": ("notes.md", b"# Heading\n\nSome **body** text.", "text/markdown")},
    )
    assert response.status_code == 201, response.text
    doc = response.json()
    versions = _versions(client, ALICE, doc["id"])
    assert len(versions) == 1
    assert versions[0]["title"] == doc["title"]
    assert versions[0]["created_by"] == ALICE_USER
    snapshot = client.get(_version_url(doc["id"], versions[0]["id"]), headers=ALICE).json()
    assert "Heading" in snapshot["content"]
    assert "<strong>body</strong>" in snapshot["content"]


def test_patch_appends_a_snapshot_only_for_real_changes(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Original", content="<p>One</p>")
    doc_id = doc["id"]
    assert len(_versions(client, ALICE, doc_id)) == 1

    changed = client.patch(
        f"/api/documents/{doc_id}", headers=ALICE, json={"content": "<p>Two</p>"}
    )
    assert changed.status_code == 200
    versions = _versions(client, ALICE, doc_id)
    assert len(versions) == 2
    assert versions[0]["title"] == "Original"  # newest first
    assert versions[1]["title"] == "Original"
    newest = client.get(_version_url(doc_id, versions[0]["id"]), headers=ALICE).json()
    assert newest["content"] == "<p>Two</p>"

    # Identical title, identical content and content that only differs in
    # markup the sanitizer strips are all no-ops: no new snapshot.
    for payload in (
        {"title": "Original"},
        {"content": "<p>Two</p>"},
        {"content": "<p>Two</p><script>alert(1)</script>"},
        {"title": "Original", "content": "<p>Two</p>"},
    ):
        noop = client.patch(f"/api/documents/{doc_id}", headers=ALICE, json=payload)
        assert noop.status_code == 200, noop.text
        assert len(_versions(client, ALICE, doc_id)) == 2

    # A title-only change is a real change and is snapshotted.
    renamed = client.patch(
        f"/api/documents/{doc_id}", headers=ALICE, json={"title": "Renamed"}
    )
    assert renamed.status_code == 200
    versions = _versions(client, ALICE, doc_id)
    assert len(versions) == 3
    assert [version["title"] for version in versions] == ["Renamed", "Original", "Original"]


def test_versions_are_listed_newest_first_without_content(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="V0", content="<p>0</p>")
    doc_id = doc["id"]
    for index in range(1, 4):
        response = client.patch(
            f"/api/documents/{doc_id}",
            headers=ALICE,
            json={"title": f"V{index}", "content": f"<p>{index}</p>"},
        )
        assert response.status_code == 200
    versions = _versions(client, ALICE, doc_id)
    assert [version["title"] for version in versions] == ["V3", "V2", "V1", "V0"]
    ids = [version["id"] for version in versions]
    assert ids == sorted(ids, reverse=True)
    for version in versions:
        assert "content" not in version
        assert version["created_by"] == ALICE_USER
        assert version["created_at"].endswith("Z")


# --------------------------------------------------------------------------- #
# Access control
# --------------------------------------------------------------------------- #


def test_owner_read_share_and_write_share_can_read_versions(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Shared", content="<p>Body</p>")
    doc_id = doc["id"]
    version_id = _versions(client, ALICE, doc_id)[0]["id"]
    share_document(client, ALICE, doc_id, "bob@ajaia.demo", "read")
    share_document(client, ALICE, doc_id, "charlie@ajaia.demo", "write")

    for headers in (ALICE, BOB, CHARLIE):
        listing_response = client.get(f"/api/documents/{doc_id}/versions", headers=headers)
        assert listing_response.status_code == 200, listing_response.text
        assert len(listing_response.json()["versions"]) == 1
        detail_response = client.get(_version_url(doc_id, version_id), headers=headers)
        assert detail_response.status_code == 200, detail_response.text
        assert detail_response.json()["content"] == "<p>Body</p>"


def test_unrelated_and_missing_documents_return_404(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Private", content="<p>Secret</p>")
    version_id = _versions(client, ALICE, doc["id"])[0]["id"]

    for method, path in (
        ("GET", f"/api/documents/{doc['id']}/versions"),
        ("GET", _version_url(doc["id"], version_id)),
        ("POST", f"{_version_url(doc['id'], version_id)}/restore"),
    ):
        for headers in (BOB, CHARLIE):
            response = client.request(method, path, headers=headers)
            assert response.status_code == 404, (path, response.text)
            assert response.json() == {"detail": "Document not found."}

    # A document that does not exist is indistinguishable from one the caller
    # cannot see.
    for method, path in (
        ("GET", "/api/documents/999/versions"),
        ("GET", _version_url(999, 1)),
        ("POST", f"{_version_url(999, 1)}/restore"),
    ):
        response = client.request(method, path, headers=ALICE)
        assert response.status_code == 404
        assert set(response.json()) == {"detail"}


def test_version_from_another_document_is_not_found(client: TestClient) -> None:
    first = create_document(client, ALICE, title="First")
    second = create_document(client, ALICE, title="Second")
    first_version = _versions(client, ALICE, first["id"])[0]["id"]
    response = client.get(_version_url(second["id"], first_version), headers=ALICE)
    assert response.status_code == 404
    assert response.json() == {"detail": "Version not found."}
    restore = _restore(client, ALICE, second["id"], first_version)
    assert restore.status_code == 404
    assert restore.json() == {"detail": "Version not found."}
    # A missing version id is a 404 as well.
    assert client.get(_version_url(first["id"], 99999), headers=ALICE).status_code == 404


@pytest.mark.parametrize(
    "headers", [{}, {"X-User-Id": ""}, {"X-User-Id": "999"}, {"X-User-Id": "abc"}]
)
def test_version_routes_require_a_valid_user(client: TestClient, headers: dict[str, str]) -> None:
    doc = create_document(client, ALICE, title="Auth")
    version_id = _versions(client, ALICE, doc["id"])[0]["id"]
    for method, path in (
        ("GET", f"/api/documents/{doc['id']}/versions"),
        ("GET", _version_url(doc["id"], version_id)),
        ("POST", f"{_version_url(doc['id'], version_id)}/restore"),
    ):
        response = client.request(method, path, headers=headers)
        assert response.status_code == 401
        assert isinstance(response.json()["detail"], str)


def test_read_share_cannot_restore_but_write_share_can(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="V0", content="<p>0</p>")
    doc_id = doc["id"]
    client.patch(
        f"/api/documents/{doc_id}", headers=ALICE, json={"title": "V1", "content": "<p>1</p>"}
    )
    versions = _versions(client, ALICE, doc_id)
    oldest_id = versions[-1]["id"]
    share_document(client, ALICE, doc_id, "bob@ajaia.demo", "read")
    share_document(client, ALICE, doc_id, "charlie@ajaia.demo", "write")

    forbidden = _restore(client, BOB, doc_id, oldest_id)
    assert forbidden.status_code == 403
    assert forbidden.json() == {"detail": "You only have read access to this document."}
    assert client.get(f"/api/documents/{doc_id}", headers=ALICE).json()["title"] == "V1"

    allowed = _restore(client, CHARLIE, doc_id, oldest_id)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["title"] == "V0"
    assert allowed.json()["content"] == "<p>0</p>"


# --------------------------------------------------------------------------- #
# Restore
# --------------------------------------------------------------------------- #


def test_restore_reverts_content_and_appends_a_snapshot_for_the_caller(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Original", content="<p>First</p>")
    doc_id = doc["id"]
    client.patch(
        f"/api/documents/{doc_id}",
        headers=ALICE,
        json={"title": "Changed", "content": "<p>Second</p>"},
    )
    original_version = _versions(client, ALICE, doc_id)[-1]

    response = _restore(client, ALICE, doc_id, original_version["id"])
    assert response.status_code == 200, response.text
    restored = response.json()
    # Same shape as GET /api/documents/{id}.
    assert set(restored) == {
        "id",
        "title",
        "owner",
        "access",
        "created_at",
        "updated_at",
        "content",
        "shares",
    }
    assert restored["id"] == doc_id
    assert restored["title"] == "Original"
    assert restored["content"] == "<p>First</p>"
    assert restored["access"] == "owner"
    assert restored["updated_at"].endswith("Z")
    assert restored["updated_at"] > doc["updated_at"]
    assert restored["created_at"] == doc["created_at"]  # restore is not a new document

    versions = _versions(client, ALICE, doc_id)
    assert len(versions) == 3
    assert versions[0]["title"] == "Original"
    assert versions[0]["created_by"] == ALICE_USER
    newest = client.get(_version_url(doc_id, versions[0]["id"]), headers=ALICE).json()
    assert newest["content"] == "<p>First</p>"

    # Restoring the version that matches the current state still appends one.
    identical = _restore(client, ALICE, doc_id, versions[0]["id"])
    assert identical.status_code == 200
    assert identical.json()["title"] == "Original"
    versions = _versions(client, ALICE, doc_id)
    assert len(versions) == 4
    assert versions[0]["id"] > versions[1]["id"]

    # No additional document was created.
    assert [item["id"] for item in listing(client, ALICE)["owned"]] == [doc_id]


def test_restore_snapshot_is_attributed_to_the_restoring_user(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="V0", content="<p>0</p>")
    doc_id = doc["id"]
    client.patch(
        f"/api/documents/{doc_id}", headers=ALICE, json={"title": "V1", "content": "<p>1</p>"}
    )
    oldest = _versions(client, ALICE, doc_id)[-1]
    share_document(client, ALICE, doc_id, "bob@ajaia.demo", "write")

    response = _restore(client, BOB, doc_id, oldest["id"])
    assert response.status_code == 200, response.text
    assert response.json()["access"] == "write"
    assert response.json()["shares"] == []  # shares stay owner-only
    newest = _versions(client, BOB, doc_id)[0]
    assert newest["created_by"] == {"id": 2, "email": "bob@ajaia.demo", "name": "Bob"}
    assert newest["title"] == "V0"


# --------------------------------------------------------------------------- #
# Retention and database integrity
# --------------------------------------------------------------------------- #


def test_only_the_newest_versions_are_retained(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="V0", content="<p>0</p>")
    doc_id = doc["id"]
    # One initial snapshot plus 54 title changes = 55 snapshots, pruned to 50.
    for index in range(1, 55):
        response = client.patch(
            f"/api/documents/{doc_id}", headers=ALICE, json={"title": f"V{index}"}
        )
        assert response.status_code == 200, response.text

    versions = _versions(client, ALICE, doc_id)
    assert len(versions) == MAX_VERSIONS_PER_DOCUMENT == 50
    assert [version["title"] for version in versions] == [
        f"V{index}" for index in range(54, 4, -1)
    ]
    ids = [version["id"] for version in versions]
    assert ids == sorted(ids, reverse=True)
    # The five oldest snapshots (V0..V4) were pruned.
    assert min(ids) == versions[-1]["id"]


def test_deleting_a_document_cascades_to_its_versions(app, client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Disposable", content="<p>Body</p>")
    doc_id = doc["id"]
    client.patch(f"/api/documents/{doc_id}", headers=ALICE, json={"content": "<p>Edited</p>"})
    assert len(_versions(client, ALICE, doc_id)) == 2

    assert client.delete(f"/api/documents/{doc_id}", headers=ALICE).status_code == 204
    with app.state.session_factory() as session:
        remaining = session.scalar(
            select(func.count())
            .select_from(DocumentVersion)
            .where(DocumentVersion.document_id == doc_id)
        )
        assert remaining == 0


def test_deleting_the_author_keeps_the_version_without_an_author(app, client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Authored", content="<p>Body</p>")
    doc_id = doc["id"]
    share_document(client, ALICE, doc_id, "bob@ajaia.demo", "write")
    assert client.patch(
        f"/api/documents/{doc_id}", headers=BOB, json={"title": "Bob's edit"}
    ).status_code == 200
    versions = _versions(client, ALICE, doc_id)
    assert versions[0]["created_by"]["id"] == 2

    with app.state.session_factory() as session:
        bob = session.get(User, 2)
        assert bob is not None
        session.delete(bob)
        session.commit()

    versions = _versions(client, ALICE, doc_id)
    assert len(versions) == 2
    assert versions[0]["created_by"] is None
    assert versions[0]["title"] == "Bob's edit"
