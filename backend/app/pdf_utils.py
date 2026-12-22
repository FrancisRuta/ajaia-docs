"""Render a document's title and sanitized HTML content as a PDF."""
from __future__ import annotations

import html
import io
import logging
import re

from xhtml2pdf import pisa

from .html_utils import sanitize_html

logger = logging.getLogger(__name__)


class PdfGenerationError(RuntimeError):
    """Raised when a document cannot be converted to PDF."""


# xhtml2pdf has no scripting support; strip these element pairs (including
# their contents) up front. sanitize_html() drops them as well, so this is
# defence in depth and lets a raw <style> block never reach the renderer.
_SCRIPT_STYLE_BLOCK = re.compile(
    r"<\s*(script|style)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)

_PDF_CSS = """
@page {
  size: A4;
  margin: 18mm 16mm 20mm 16mm;
}
body {
  font-family: Helvetica, Arial, sans-serif;
  font-size: 11pt;
  line-height: 1.45;
  color: #1f2933;
}
h1, h2, h3, h4, h5, h6 {
  font-family: Helvetica, Arial, sans-serif;
  color: #111827;
  margin: 14pt 0 6pt 0;
  line-height: 1.25;
}
h1 { font-size: 20pt; }
h2 { font-size: 16pt; }
h3 { font-size: 13pt; }
h4, h5, h6 { font-size: 11.5pt; }
/* The exported title is always the first heading of the document. */
h1.doc-title {
  font-size: 22pt;
  margin: 0 0 14pt 0;
  padding-bottom: 8pt;
  border-bottom: 1pt solid #cbd5e1;
}
p { margin: 0 0 8pt 0; }
a { color: #1d4ed8; text-decoration: underline; }
ul, ol {
  margin: 0 0 10pt 0;
  padding-left: 20pt;
}
ul { list-style-type: disc; }
ol { list-style-type: decimal; }
li { margin: 0 0 3pt 0; }
ul ul, ol ol, ul ol, ol ul { margin-top: 3pt; margin-bottom: 3pt; }
blockquote {
  margin: 8pt 0 10pt 0;
  padding: 6pt 10pt;
  border-left: 3pt solid #94a3b8;
  background-color: #f8fafc;
  color: #334155;
}
code, pre {
  font-family: Courier, "Courier New", monospace;
  font-size: 9.5pt;
}
code {
  color: #7c2d12;
  background-color: #f1f5f9;
  padding: 1pt 2pt;
}
pre {
  margin: 0 0 10pt 0;
  padding: 8pt 10pt;
  border: 1pt solid #cbd5e1;
  background-color: #f8fafc;
  white-space: pre-wrap;
  word-wrap: break-word;
}
table {
  width: 100%;
  margin: 8pt 0 12pt 0;
}
th, td {
  border: 1pt solid #94a3b8;
  padding: 4pt 6pt;
  vertical-align: top;
  text-align: left;
  font-size: 10pt;
}
th {
  background-color: #e2e8f0;
  font-weight: bold;
}
""".strip()


def _strip_script_style(value: str) -> str:
    """Remove complete <script> and <style> blocks from raw HTML."""
    return _SCRIPT_STYLE_BLOCK.sub("", value)


def _build_html(title: str, content: str) -> str:
    """Wrap the sanitized content in a minimal, self-contained HTML document."""
    safe_title = html.escape(title, quote=True)
    return (
        "<!DOCTYPE html>"
        '<html lang="en">'
        "<head>"
        '<meta charset="utf-8">'
        "<title>{title}</title>"
        "<style>{css}</style>"
        "</head>"
        "<body>"
        '<h1 class="doc-title">{title}</h1>'
        "{content}"
        "</body>"
        "</html>"
    ).format(title=safe_title, css=_PDF_CSS, content=content)


def document_to_pdf(title: str, content: str) -> bytes:
    """Convert a document to PDF bytes.

    ``content`` is re-sanitized here even though the stored copy already was:
    the sanitizer is the XSS allowlist, and running it again makes this
    function safe to call with any caller-supplied HTML. The title is always
    HTML-escaped. Any renderer failure raises ``PdfGenerationError``.
    """
    clean_content = sanitize_html(_strip_script_style(content or ""))
    markup = _build_html(title or "", clean_content)
    buffer = io.BytesIO()
    try:
        result = pisa.CreatePDF(src=markup, dest=buffer, encoding="utf-8")
    except Exception as exc:  # pisa raises a variety of parser/render errors
        raise PdfGenerationError("Could not render the document as PDF.") from exc
    if getattr(result, "err", 0):
        raise PdfGenerationError("The PDF renderer reported errors.")
    data = buffer.getvalue()
    if not data.startswith(b"%PDF"):
        raise PdfGenerationError("The PDF renderer did not produce a PDF document.")
    return data
