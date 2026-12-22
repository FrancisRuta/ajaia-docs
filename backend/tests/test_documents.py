"""Document CRUD, listing, validation, auth, sanitization and persistence."""
from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from tests.helpers import (
    ALICE,
    BOB,
    CHARLIE,
    create_document,
    listing,
    parse_utc,
)

CONTENT_LIMIT = 10 * 1024 * 1024


# --------------------------------------------------------------------------- #
# Authentication
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-User-Id": ""}, {"X-User-Id": "abc"}, {"X-User-Id": "999"}, {"X-User-Id": "1.5"}],
    ids=["missing", "empty", "not-an-integer", "unknown-user", "float"],
)
def test_list_documents_rejects_missing_or_invalid_user(client: TestClient, headers) -> None:
    response = client.get("/api/documents", headers=headers)
    assert response.status_code == 401
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("GET", "/api/documents", {}),
        ("POST", "/api/documents", {"json": {}}),
        ("GET", "/api/documents/1", {}),
        ("PATCH", "/api/documents/1", {"json": {"title": "New"}}),
        ("DELETE", "/api/documents/1", {}),
        (
            "POST",
            "/api/documents/1/share",
            {"json": {"email": "bob@ajaia.demo", "permission": "read"}},
        ),
        ("DELETE", "/api/documents/1/share/2", {}),
        (
            "POST",
            "/api/documents/upload",
            {"files": {"file": ("notes.txt", b"hello", "text/plain")}},
        ),
    ],
)
@pytest.mark.parametrize("headers", [{}, {"X-User-Id": "999"}], ids=["missing", "unknown"])
def test_every_document_route_requires_a_valid_user(
    client: TestClient, method: str, path: str, kwargs: dict, headers: dict
) -> None:
    response = client.request(method, path, headers=headers, **kwargs)
    assert response.status_code == 401
    assert isinstance(response.json()["detail"], str)


# --------------------------------------------------------------------------- #
# Create / read
# --------------------------------------------------------------------------- #


def test_create_document_defaults(client: TestClient) -> None:
    response = client.post("/api/documents", headers=ALICE, json={})
    assert response.status_code == 201
    doc = response.json()
    assert isinstance(doc["id"], int) and doc["id"] > 0
    assert doc["title"] == "Untitled document"
    assert doc["content"] == ""
    assert doc["owner"] == {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"}
    assert doc["access"] == "owner"
    assert doc["shares"] == []
    assert set(doc) == {
        "id",
        "title",
        "owner",
        "access",
        "created_at",
        "updated_at",
        "content",
        "shares",
    }
    created = parse_utc(doc["created_at"])
    updated = parse_utc(doc["updated_at"])
    assert updated >= created
    assert abs((datetime.now(timezone.utc) - created).total_seconds()) < 30


def test_create_document_without_a_body_uses_defaults(client: TestClient) -> None:
    response = client.post("/api/documents", headers=ALICE)
    assert response.status_code == 201
    assert response.json()["title"] == "Untitled document"
    assert response.json()["content"] == ""


def test_create_document_accepts_title_and_sanitized_content(client: TestClient) -> None:
    response = client.post(
        "/api/documents",
        headers=ALICE,
        json={
            "title": "  Meeting notes  ",
            "content": (
                '<h2 onclick="steal()">Agenda</h2>'
                '<script>alert("xss")</script>'
                "<p>Hello <strong>team</strong></p>"
            ),
        },
    )
    assert response.status_code == 201
    doc = response.json()
    assert doc["title"] == "Meeting notes"
    assert doc["content"] == "<h2>Agenda</h2><p>Hello <strong>team</strong></p>"


def test_get_document_returns_detail(client: TestClient) -> None:
    created = create_document(client, ALICE, title="Detail", content="<p>Body</p>")
    response = client.get(f"/api/documents/{created['id']}", headers=ALICE)
    assert response.status_code == 200
    assert response.json() == created


def test_get_missing_document_returns_404(client: TestClient) -> None:
    response = client.get("/api/documents/424242", headers=ALICE)
    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found."}


# --------------------------------------------------------------------------- #
# Update
# --------------------------------------------------------------------------- #


def test_patch_renames_and_saves_content(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Draft", content="<p>v1</p>")
    response = client.patch(
        f"/api/documents/{doc['id']}",
        headers=ALICE,
        json={"title": "  Final  ", "content": "<p onclick='x'>v2</p>"},
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["id"] == doc["id"]
    assert updated["title"] == "Final"
    assert updated["content"] == "<p>v2</p>"
    assert updated["access"] == "owner"
    assert parse_utc(updated["updated_at"]) > parse_utc(doc["updated_at"])

    # Saving only one field leaves the other one untouched.
    title_only = client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"title": "Final v2"}
    )
    assert title_only.status_code == 200
    assert title_only.json()["title"] == "Final v2"
    assert title_only.json()["content"] == "<p>v2</p>"

    content_only = client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"content": "<p>v3</p>"}
    )
    assert content_only.status_code == 200
    assert content_only.json()["title"] == "Final v2"
    assert content_only.json()["content"] == "<p>v3</p>"

    reopened = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert reopened["title"] == "Final v2"
    assert reopened["content"] == "<p>v3</p>"


def test_rename_save_reopen_persists_across_app_instances(app_factory) -> None:
    with TestClient(app_factory()) as first_client:
        doc = create_document(
            first_client, ALICE, title="Persisted", content="<p>original</p>"
        )
        response = first_client.patch(
            f"/api/documents/{doc['id']}",
            headers=ALICE,
            json={"title": "Persisted (edited)", "content": "<p>edited and saved</p>"},
        )
        assert response.status_code == 200

    with TestClient(app_factory()) as second_client:
        reopened = second_client.get(f"/api/documents/{doc['id']}", headers=ALICE)
        assert reopened.status_code == 200
        body = reopened.json()
        assert body["title"] == "Persisted (edited)"
        assert body["content"] == "<p>edited and saved</p>"
        owned = listing(second_client, ALICE)["owned"]
        assert [d["id"] for d in owned] == [doc["id"]]
        assert owned[0]["title"] == "Persisted (edited)"
        assert second_client.get("/api/users").json() == [
            {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"},
            {"id": 2, "email": "bob@ajaia.demo", "name": "Bob"},
            {"id": 3, "email": "charlie@ajaia.demo", "name": "Charlie"},
        ]


def test_patch_empty_body_returns_400(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    for kwargs in (
        {},
        {"json": {}},
        {"json": {"title": None}},
        {"json": {"content": None}},
        {"json": {"title": None, "content": None}},
    ):
        response = client.patch(f"/api/documents/{doc['id']}", headers=ALICE, **kwargs)
        assert response.status_code == 400, kwargs
        body = response.json()
        assert set(body) == {"detail"}
        assert isinstance(body["detail"], str)


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "\n\t "},
        {"title": "x" * 201},
        {"title": 123},
        {"title": ["a"]},
        {"title": {"a": 1}},
        {"content": 123},
        {"content": ["<p>x</p>"]},
    ],
)
def test_patch_invalid_field_types_or_titles_return_422(
    client: TestClient, payload: dict
) -> None:
    doc = create_document(client, ALICE)
    response = client.patch(f"/api/documents/{doc['id']}", headers=ALICE, json=payload)
    assert response.status_code == 422, payload
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    unchanged = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert unchanged["title"] == "Untitled document"
    assert unchanged["content"] == ""


def test_title_length_boundaries(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    max_title = "t" * 200
    response = client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"title": f"  {max_title}  "}
    )
    assert response.status_code == 200
    assert response.json()["title"] == max_title
    one_char = client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"title": " a "}
    )
    assert one_char.status_code == 200
    assert one_char.json()["title"] == "a"


def test_content_limit_is_measured_in_utf8_bytes(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    too_big = client.patch(
        f"/api/documents/{doc['id']}",
        headers=ALICE,
        json={"content": "a" * (CONTENT_LIMIT + 1)},
    )
    assert too_big.status_code == 413
    assert set(too_big.json()) == {"detail"}
    assert isinstance(too_big.json()["detail"], str)

    # Each "é" is two UTF-8 bytes, so just over half the character count is over the limit.
    multibyte = client.patch(
        f"/api/documents/{doc['id']}",
        headers=ALICE,
        json={"content": "é" * (CONTENT_LIMIT // 2 + 1)},
    )
    assert multibyte.status_code == 413

    # Exactly at the limit is accepted.
    at_limit = client.patch(
        f"/api/documents/{doc['id']}",
        headers=ALICE,
        json={"content": "a" * CONTENT_LIMIT},
    )
    assert at_limit.status_code == 200
    assert len(at_limit.json()["content"]) == CONTENT_LIMIT


def test_create_document_over_content_limit_returns_413(client: TestClient) -> None:
    response = client.post(
        "/api/documents", headers=ALICE, json={"content": "a" * (CONTENT_LIMIT + 1)}
    )
    assert response.status_code == 413
    assert isinstance(response.json()["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


def test_patch_missing_document_returns_404(client: TestClient) -> None:
    response = client.patch(
        "/api/documents/9999", headers=ALICE, json={"title": "Nope"}
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found."}


# --------------------------------------------------------------------------- #
# Delete
# --------------------------------------------------------------------------- #


def test_delete_document_removes_it_for_the_owner(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    deleted = client.delete(f"/api/documents/{doc['id']}", headers=ALICE)
    assert deleted.status_code == 204
    assert deleted.content == b""
    gone = client.get(f"/api/documents/{doc['id']}", headers=ALICE)
    assert gone.status_code == 404
    assert gone.json() == {"detail": "Document not found."}
    assert listing(client, ALICE) == {"owned": [], "shared": []}
    assert client.delete(f"/api/documents/{doc['id']}", headers=ALICE).status_code == 404
    assert client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"title": "After delete"}
    ).status_code == 404


# --------------------------------------------------------------------------- #
# Access isolation and listings
# --------------------------------------------------------------------------- #


def test_unrelated_user_gets_404_for_get_patch_and_delete(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Private")
    assert client.get(f"/api/documents/{doc['id']}", headers=BOB).status_code == 404
    assert client.patch(
        f"/api/documents/{doc['id']}", headers=BOB, json={"title": "hacked"}
    ).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=BOB).status_code == 404
    assert client.get(f"/api/documents/{doc['id']}", headers=CHARLIE).status_code == 404
    unchanged = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert unchanged["title"] == "Private"


def test_owned_listing_only_contains_callers_documents(client: TestClient) -> None:
    alice_doc = create_document(client, ALICE, title="Alice's")
    bob_doc = create_document(client, BOB, title="Bob's")
    charlie_doc = create_document(client, CHARLIE, title="Charlie's")
    assert [d["id"] for d in listing(client, ALICE)["owned"]] == [alice_doc["id"]]
    assert [d["id"] for d in listing(client, BOB)["owned"]] == [bob_doc["id"]]
    assert [d["id"] for d in listing(client, CHARLIE)["owned"]] == [charlie_doc["id"]]


def test_summary_shape_in_listing(client: TestClient) -> None:
    create_document(client, ALICE, title="Summary shape", content="<p>body</p>")
    summary = listing(client, ALICE)["owned"][0]
    assert set(summary) == {"id", "title", "owner", "access", "created_at", "updated_at"}
    assert summary["owner"] == {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"}
    assert summary["access"] == "owner"
    parse_utc(summary["created_at"])
    parse_utc(summary["updated_at"])


def test_owned_listing_is_sorted_by_updated_at_desc(client: TestClient) -> None:
    first = create_document(client, ALICE, title="first")
    time.sleep(0.02)
    second = create_document(client, ALICE, title="second")
    time.sleep(0.02)
    third = create_document(client, ALICE, title="third")
    owned = listing(client, ALICE)["owned"]
    assert [d["id"] for d in owned] == [third["id"], second["id"], first["id"]]
    assert all(d["access"] == "owner" for d in owned)

    time.sleep(0.02)
    renamed = client.patch(
        f"/api/documents/{first['id']}", headers=ALICE, json={"title": "first, renamed"}
    )
    assert renamed.status_code == 200
    assert [d["id"] for d in listing(client, ALICE)["owned"]] == [
        first["id"],
        third["id"],
        second["id"],
    ]


# --------------------------------------------------------------------------- #
# HTML sanitization (stored-XSS boundary)
# --------------------------------------------------------------------------- #

DANGEROUS_HTML = (
    '<p onclick="steal()">Hello <strong>world</strong>'
    '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    '<a href="javascript:alert(1)">bad link</a>'
    '<a href="data:text/html;base64,PHNjcmlwdD4=">data link</a>'
    '<a href="/relative/path">relative link</a>'
    '<iframe src="https://evil.example"></iframe>'
    "<style>body { display: none }</style>"
    '<a href="https://example.com/docs" target="_blank" onmouseover="steal()">good link</a>'
    '<a href="mailto:team@example.com">mail</a><a href="http://example.com">http</a></p>'
)


def _assert_sanitized(content: str) -> None:
    for forbidden in (
        "<script",
        "alert(",
        "onclick",
        "onerror",
        "onmouseover",
        "javascript:",
        "data:text/html",
        "<iframe",
        "<style",
        "<img",
        'target="',
        "steal()",
        "display: none",
    ):
        assert forbidden not in content, (forbidden, content)
    assert '<a href="https://example.com/docs" rel="noopener noreferrer">good link</a>' in content
    assert '<a href="mailto:team@example.com" rel="noopener noreferrer">mail</a>' in content
    assert '<a href="http://example.com" rel="noopener noreferrer">http</a>' in content
    assert '<a rel="noopener noreferrer">bad link</a>' in content
    assert '<a rel="noopener noreferrer">relative link</a>' in content


def test_create_sanitizes_html(client: TestClient) -> None:
    response = client.post(
        "/api/documents", headers=ALICE, json={"content": DANGEROUS_HTML}
    )
    assert response.status_code == 201
    _assert_sanitized(response.json()["content"])


def test_patch_sanitizes_html_and_the_stored_copy(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    response = client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"content": DANGEROUS_HTML}
    )
    assert response.status_code == 200
    _assert_sanitized(response.json()["content"])
    stored = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()["content"]
    _assert_sanitized(stored)
    assert stored == response.json()["content"]


def test_allowed_formatting_round_trips_unchanged(client: TestClient) -> None:
    html = (
        "<h1>Title</h1><h2>Sub</h2><h3>H3</h3><h4>H4</h4><h5>H5</h5><h6>H6</h6>"
        "<p><strong>bold</strong> <b>b</b> <em>em</em> <i>i</i> <u>u</u></p>"
        "<ul><li>one</li></ul><ol><li>two</li></ol>"
        "<blockquote>quote</blockquote><pre><code>code</code></pre>"
        "<div>div<br>line</div>"
    )
    doc = create_document(client, ALICE)
    response = client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"content": html}
    )
    assert response.status_code == 200
    assert response.json()["content"] == html


def test_validation_errors_always_use_the_detail_string_shape(client: TestClient) -> None:
    doc = create_document(client, ALICE)
    invalid_body = client.patch(
        f"/api/documents/{doc['id']}", headers=ALICE, json={"content": 123}
    )
    assert invalid_body.status_code == 422
    assert set(invalid_body.json()) == {"detail"}
    assert isinstance(invalid_body.json()["detail"], str)

    invalid_path = client.get("/api/documents/not-a-number", headers=ALICE)
    assert invalid_path.status_code == 422
    assert set(invalid_path.json()) == {"detail"}
    assert isinstance(invalid_path.json()["detail"], str)

    invalid_create = client.post(
        "/api/documents",
        headers={**ALICE, "Content-Type": "application/json"},
        content=b"{not json",
    )
    assert invalid_create.status_code == 422
    assert set(invalid_create.json()) == {"detail"}
    assert isinstance(invalid_create.json()["detail"], str)
