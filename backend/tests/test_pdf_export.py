"""PDF export: response contract, rendered content, permissions and failures."""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import pdf_utils, routes
from app.pdf_utils import PdfGenerationError, document_to_pdf
from tests.helpers import ALICE, BOB, CHARLIE, create_document, share_document


def _export(client: TestClient, headers: dict[str, str], doc_id: int):
    return client.get(f"/api/documents/{doc_id}/export/pdf", headers=headers)


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _version_count(client: TestClient, headers: dict[str, str], doc_id: int) -> int:
    response = client.get(f"/api/documents/{doc_id}/versions", headers=headers)
    assert response.status_code == 200, response.text
    return len(response.json()["versions"])


RICH_CONTENT = (
    "<h2>Summary</h2>"
    "<p>Paragraph body with <strong>bold</strong> words.</p>"
    "<ul><li>First bullet</li><li>Second bullet</li></ul>"
    "<ol><li>Step one</li><li>Step two</li></ol>"
    "<blockquote>Quoted wisdom</blockquote>"
    "<pre><code>print('hello world')</code></pre>"
    "<table><thead><tr><th>Name</th><th>Qty</th></tr></thead>"
    "<tbody><tr><td>Apples</td><td>3</td></tr></tbody></table>"
)


# --------------------------------------------------------------------------- #
# Response contract
# --------------------------------------------------------------------------- #


def test_export_returns_a_pdf_attachment_with_the_document_title(client: TestClient) -> None:
    doc = create_document(
        client,
        ALICE,
        title="Quarterly Report: Q4 2026",
        content="<p>Revenue grew steadily.</p>",
    )
    response = _export(client, ALICE, doc["id"])
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        'attachment; filename="Quarterly-Report-Q4-2026.pdf"'
    )
    assert response.content.startswith(b"%PDF")
    text = _pdf_text(response.content)
    assert "Quarterly Report: Q4 2026" in text
    assert "Revenue grew steadily." in text


def test_export_renders_lists_tables_quotes_and_code_block(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Rendered document", content=RICH_CONTENT)
    response = _export(client, ALICE, doc["id"])
    assert response.status_code == 200, response.text
    text = _pdf_text(response.content)
    for expected in (
        "Rendered document",
        "Summary",
        "Paragraph body with bold words.",
        "First bullet",
        "Second bullet",
        "Step one",
        "Step two",
        "Quoted wisdom",
        "print('hello world')",
        "Name",
        "Qty",
        "Apples",
    ):
        assert expected in text, expected


def test_export_drops_scripts_and_styles(client: TestClient) -> None:
    content = (
        "<p>Visible body.</p>"
        "<script>window.alert('injected script')</script>"
        "<style>body { color: red; }</style>"
        "<p>Still visible.</p>"
    )
    doc = create_document(client, ALICE, title="Safe render", content=content)
    text = _pdf_text(_export(client, ALICE, doc["id"]).content)
    assert "Visible body." in text
    assert "Still visible." in text
    assert "injected script" not in text
    assert "color: red" not in text


def test_export_without_a_title_uses_the_fallback_filename(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="日本語 ???", content="<p>Body</p>")
    response = _export(client, ALICE, doc["id"])
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="document.pdf"'
    assert response.content.startswith(b"%PDF")


def test_export_filename_is_ascii_and_cannot_break_the_header(client: TestClient) -> None:
    doc = create_document(
        client, ALICE, title='Résumé "Q4"\r\nX-Injected: yes / 2026', content="<p>Body</p>"
    )
    response = _export(client, ALICE, doc["id"])
    assert response.status_code == 200, response.text
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment; filename=")
    filename = disposition[len("attachment; filename=") :].strip('"')
    assert filename.endswith(".pdf")
    assert filename == "Resume-Q4-X-Injected-yes-2026.pdf"
    assert filename.isascii()
    for forbidden in ('"', "\r", "\n"):
        assert forbidden not in filename


# --------------------------------------------------------------------------- #
# Permissions
# --------------------------------------------------------------------------- #


def test_read_and_write_shares_may_export(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Shared export", content="<p>Body</p>")
    doc_id = doc["id"]
    share_document(client, ALICE, doc_id, "bob@ajaia.demo", "read")
    share_document(client, ALICE, doc_id, "charlie@ajaia.demo", "write")
    for headers in (ALICE, BOB, CHARLIE):
        response = _export(client, headers, doc_id)
        assert response.status_code == 200, response.text
        assert response.content.startswith(b"%PDF")


def test_export_by_an_unrelated_user_or_for_a_missing_document_is_404(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Private", content="<p>Secret</p>")
    for headers in (BOB, CHARLIE):
        response = _export(client, headers, doc["id"])
        assert response.status_code == 404
        assert response.json() == {"detail": "Document not found."}
    missing = _export(client, ALICE, 999)
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Document not found."}


@pytest.mark.parametrize(
    "headers",
    [{}, {"X-User-Id": ""}, {"X-User-Id": "abc"}, {"X-User-Id": "999"}],
    ids=["missing", "empty", "not-an-integer", "unknown-user"],
)
def test_export_requires_a_valid_user(client: TestClient, headers: dict[str, str]) -> None:
    doc = create_document(client, ALICE, title="Auth", content="<p>Body</p>")
    response = _export(client, headers, doc["id"])
    assert response.status_code == 401
    assert isinstance(response.json()["detail"], str)


# --------------------------------------------------------------------------- #
# No side effects
# --------------------------------------------------------------------------- #


def test_export_does_not_mutate_the_document_or_add_versions(client: TestClient) -> None:
    doc = create_document(client, ALICE, title="Read-only export", content="<p>Body</p>")
    doc_id = doc["id"]
    before = client.get(f"/api/documents/{doc_id}", headers=ALICE).json()
    versions_before = _version_count(client, ALICE, doc_id)

    assert _export(client, ALICE, doc_id).status_code == 200

    after = client.get(f"/api/documents/{doc_id}", headers=ALICE).json()
    assert after == before
    assert _version_count(client, ALICE, doc_id) == versions_before == 1


# --------------------------------------------------------------------------- #
# Failure handling
# --------------------------------------------------------------------------- #


def test_renderer_failure_returns_a_clean_500(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = create_document(client, ALICE, title="Broken render", content="<p>Body</p>")

    def _boom(title: str, content: str) -> bytes:
        raise PdfGenerationError("simulated failure")

    monkeypatch.setattr(routes, "document_to_pdf", _boom)
    response = _export(client, ALICE, doc["id"])
    assert response.status_code == 500
    assert response.json() == {"detail": "Could not generate PDF."}
    # The document is still readable afterwards.
    assert client.get(f"/api/documents/{doc['id']}", headers=ALICE).status_code == 200


def test_document_to_pdf_wraps_renderer_exceptions(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(**_kwargs):
        raise RuntimeError("renderer exploded")

    monkeypatch.setattr(pdf_utils.pisa, "CreatePDF", _raise)
    with pytest.raises(PdfGenerationError):
        document_to_pdf("Title", "<p>Body</p>")


def test_build_html_escapes_the_title_and_keeps_sanitized_content() -> None:
    markup = pdf_utils._build_html("<b>Evil</b> & <script>", "<p>Body</p>")
    assert "<b>Evil</b>" not in markup
    assert "&lt;b&gt;Evil&lt;/b&gt; &amp; &lt;script&gt;" in markup
    assert "<p>Body</p>" in markup
    assert "@page" in markup and "size: A4" in markup


def test_document_to_pdf_re_sanitizes_content_and_strips_script_blocks() -> None:
    data = document_to_pdf(
        "Direct call",
        "<p>Body text</p><script>alert('direct')</script><style>p{color:red}</style>",
    )
    assert data.startswith(b"%PDF")
    text = _pdf_text(data)
    assert "Body text" in text
    assert "alert('direct')" not in text
    assert "color:red" not in text
