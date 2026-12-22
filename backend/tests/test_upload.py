"""File upload: .txt/.md/.docx conversion, titles, size limits and error paths."""
from __future__ import annotations

import io

import pytest
from docx import Document as WordDocument
from fastapi.testclient import TestClient

from tests.helpers import ALICE, BOB, CHARLIE, listing, parse_utc

UPLOAD_LIMIT = 10 * 1024 * 1024
DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def upload(
    client: TestClient,
    headers: dict[str, str],
    filename: str,
    data: bytes,
    *,
    title: str | None = None,
    content_type: str = "text/plain",
):
    form = {} if title is None else {"title": title}
    return client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": (filename, data, content_type)},
        data=form,
    )


def make_docx() -> bytes:
    """Build a small Word document with the formatting the editor understands."""
    doc = WordDocument()
    doc.add_heading("Project title", level=1)
    paragraph = doc.add_paragraph()
    paragraph.add_run("Bold").bold = True
    paragraph.add_run(" and ")
    paragraph.add_run("italic").italic = True
    paragraph.add_run(" and ")
    paragraph.add_run("underlined").underline = True
    doc.add_paragraph("First item", style="List Bullet")
    doc.add_paragraph("Second item", style="List Bullet")
    doc.add_paragraph("One", style="List Number")
    doc.add_paragraph("Two", style="List Number")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Cell A"
    table.cell(0, 1).text = "Cell B"
    doc.add_paragraph("<script>alert(1)</script>")
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# --------------------------------------------------------------------------- #
# Successful conversions
# --------------------------------------------------------------------------- #


def test_upload_txt_converts_to_escaped_paragraphs(client: TestClient) -> None:
    text = b"Hello <script>alert(1)</script>\nworld\n\nSecond paragraph & more"
    response = upload(client, ALICE, "notes.txt", text)
    assert response.status_code == 201
    doc = response.json()
    assert doc["title"] == "notes"
    assert doc["owner"] == {"id": 1, "email": "alice@ajaia.demo", "name": "Alice"}
    assert doc["access"] == "owner"
    assert doc["shares"] == []
    assert doc["content"] == (
        "<p>Hello &lt;script&gt;alert(1)&lt;/script&gt;<br>world</p>"
        "<p>Second paragraph &amp; more</p>"
    )
    assert "<script" not in doc["content"]
    detail = client.get(f"/api/documents/{doc['id']}", headers=ALICE)
    assert detail.status_code == 200
    assert detail.json()["content"] == doc["content"]
    assert [d["id"] for d in listing(client, ALICE)["owned"]] == [doc["id"]]


def test_upload_md_converts_markdown_then_sanitizes(client: TestClient) -> None:
    markdown = (
        "# Project title\n\n"
        "Some **bold** text, *emphasis* and a [link](https://example.com).\n\n"
        "<script>alert(1)</script>\n<img src=x onerror=alert(2)>\n\n"
        "[bad](javascript:alert(3)) and <a href=\"javascript:alert(4)\" onclick=\"x\">raw</a>\n\n"
        "- one\n- two\n\n"
        "```python\nprint('hi')\n```\n"
    )
    response = upload(
        client,
        ALICE,
        "README.MD",
        markdown.encode("utf-8"),
        content_type="text/markdown",
    )
    assert response.status_code == 201
    doc = response.json()
    assert doc["title"] == "README"
    content = doc["content"]
    assert "<h1>Project title</h1>" in content
    assert "<strong>bold</strong>" in content
    assert "<em>emphasis</em>" in content
    assert '<a href="https://example.com" rel="noopener noreferrer">link</a>' in content
    assert "<li>one</li>" in content and "<li>two</li>" in content
    assert "<pre><code>" in content and "print('hi')" in content
    for forbidden in ("<script", "alert(1)", "alert(2)", "alert(3)", "alert(4)", "onerror", "onclick", "<img", "javascript:"):
        assert forbidden not in content, (forbidden, content)
    stored = client.get(f"/api/documents/{doc['id']}", headers=ALICE).json()
    assert stored["content"] == content
    assert stored["title"] == "README"


def test_upload_docx_converts_to_sanitized_html(client: TestClient) -> None:
    response = upload(
        client,
        ALICE,
        "Plan.DOCX",
        make_docx(),
        content_type=DOCX_MEDIA_TYPE,
    )
    assert response.status_code == 201
    doc = response.json()
    assert doc["title"] == "Plan"
    content = doc["content"]
    assert "<h1>Project title</h1>" in content
    assert "<strong>Bold</strong>" in content
    assert "<em>italic</em>" in content
    assert "<u>underlined</u>" in content
    assert "<ul>" in content and "<li>First item</li>" in content
    assert "<ol>" in content and "<li>One</li>" in content
    assert "<table>" in content and "<td><p>Cell A</p></td>" in content
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content
    assert "<script" not in content
    stored = client.get(f"/api/documents/{doc['id']}", headers=ALICE)
    assert stored.status_code == 200
    assert stored.json()["content"] == content
    assert [d["id"] for d in listing(client, ALICE)["owned"]] == [doc["id"]]


def test_upload_filename_extension_is_case_insensitive(client: TestClient) -> None:
    assert upload(client, ALICE, "NOTES.TXT", b"hello").status_code == 201
    assert upload(client, ALICE, "Notes.Md", b"# hello").status_code == 201
    assert upload(client, ALICE, "Plan.DOCX", make_docx(), content_type=DOCX_MEDIA_TYPE).status_code == 201


def test_upload_filename_with_path_uses_base_name(client: TestClient) -> None:
    response = upload(client, ALICE, "C:\\Users\\alice\\Desktop\\plan.txt", b"hello")
    assert response.status_code == 201
    assert response.json()["title"] == "plan"


# --------------------------------------------------------------------------- #
# Titles
# --------------------------------------------------------------------------- #


def test_upload_explicit_title_wins_and_is_trimmed(client: TestClient) -> None:
    response = upload(client, ALICE, "notes.txt", b"hello", title="  Team Notes  ")
    assert response.status_code == 201
    assert response.json()["title"] == "Team Notes"


def test_upload_blank_title_falls_back_to_filename_stem(client: TestClient) -> None:
    response = upload(client, ALICE, "notes.md", b"# Hi", title="   ")
    assert response.status_code == 201
    assert response.json()["title"] == "notes"


def test_upload_default_title_uses_stem_trimmed_to_200_chars(client: TestClient) -> None:
    filename = "n" * 250 + ".md"
    response = upload(client, ALICE, filename, b"# Hi")
    assert response.status_code == 201
    assert response.json()["title"] == "n" * 200
    assert len(response.json()["title"]) == 200


def test_upload_title_falls_back_to_untitled_when_stem_is_blank(client: TestClient) -> None:
    response = upload(client, ALICE, " .txt", b"hello")
    assert response.status_code == 201
    assert response.json()["title"] == "Untitled document"


def test_upload_explicit_title_over_200_chars_returns_422(client: TestClient) -> None:
    response = upload(client, ALICE, "notes.txt", b"hello", title="t" * 201)
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


# --------------------------------------------------------------------------- #
# Error paths
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "filename",
    [
        "report.pdf",
        "notes.rtf",
        "archive.zip",
        "noextension",
        "notes.markdown",
        "notes.pdf",
        "notes.docx.exe",
        "notes.txt.exe",
        ".txt",
    ],
)
def test_upload_rejects_unsupported_extensions(client: TestClient, filename: str) -> None:
    response = upload(client, ALICE, filename, b"hello")
    assert response.status_code == 400, filename
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


def test_upload_invalid_docx_returns_400(client: TestClient) -> None:
    response = upload(
        client, ALICE, "broken.docx", b"this is not a zip archive", content_type=DOCX_MEDIA_TYPE
    )
    assert response.status_code == 400
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


def test_upload_missing_file_returns_422(client: TestClient) -> None:
    response = client.post(
        "/api/documents/upload", headers=ALICE, data={"title": "No file"}
    )
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)


@pytest.mark.parametrize("filename", ["empty.txt", "empty.md", "empty.docx"])
def test_upload_empty_file_returns_400(client: TestClient, filename: str) -> None:
    response = upload(client, ALICE, filename, b"")
    assert response.status_code == 400
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


@pytest.mark.parametrize("filename", ["binary.txt", "binary.md"])
def test_upload_invalid_utf8_returns_400(client: TestClient, filename: str) -> None:
    response = upload(client, ALICE, filename, b"\xff\xfe\x00\x01broken")
    assert response.status_code == 400
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


def test_upload_over_10mb_returns_413(client: TestClient) -> None:
    response = upload(client, ALICE, "big.txt", b"a" * (UPLOAD_LIMIT + 1))
    assert response.status_code == 413
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


def test_upload_over_10mb_docx_returns_413(client: TestClient) -> None:
    response = upload(
        client,
        ALICE,
        "big.docx",
        b"a" * (UPLOAD_LIMIT + 1),
        content_type=DOCX_MEDIA_TYPE,
    )
    assert response.status_code == 413
    body = response.json()
    assert set(body) == {"detail"}
    assert isinstance(body["detail"], str)
    assert listing(client, ALICE) == {"owned": [], "shared": []}


def test_upload_at_exactly_10mb_is_accepted(client: TestClient) -> None:
    data = b"a" * UPLOAD_LIMIT
    response = upload(client, ALICE, "limit.txt", data)
    assert response.status_code == 201
    assert response.json()["content"] == f"<p>{'a' * UPLOAD_LIMIT}</p>"


# --------------------------------------------------------------------------- #
# Auth, isolation and metadata
# --------------------------------------------------------------------------- #


def test_upload_requires_a_known_user(client: TestClient) -> None:
    assert upload(client, {}, "notes.txt", b"hello").status_code == 401
    assert upload(client, {"X-User-Id": "999"}, "notes.txt", b"hello").status_code == 401
    assert upload(client, {"X-User-Id": "abc"}, "notes.txt", b"hello").status_code == 401
    assert listing(client, ALICE) == {"owned": [], "shared": []}


def test_uploaded_document_is_private_to_the_uploader(client: TestClient) -> None:
    response = upload(client, BOB, "bob-notes.txt", b"bob's notes")
    assert response.status_code == 201
    doc = response.json()
    assert doc["owner"] == {"id": 2, "email": "bob@ajaia.demo", "name": "Bob"}
    assert [d["id"] for d in listing(client, BOB)["owned"]] == [doc["id"]]
    assert listing(client, ALICE) == {"owned": [], "shared": []}
    assert client.get(f"/api/documents/{doc['id']}", headers=ALICE).status_code == 404
    assert client.get(f"/api/documents/{doc['id']}", headers=BOB).status_code == 200


def test_uploaded_document_timestamps_are_utc_iso(client: TestClient) -> None:
    response = upload(client, CHARLIE, "ts.md", b"# Title")
    assert response.status_code == 201
    doc = response.json()
    created = parse_utc(doc["created_at"])
    updated = parse_utc(doc["updated_at"])
    assert updated >= created
