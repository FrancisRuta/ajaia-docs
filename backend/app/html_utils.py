"""HTML conversion and sanitization. This module is the stored-XSS boundary."""
from __future__ import annotations

import html
import io
import re

import markdown as markdown_lib
import mammoth
import nh3

ALLOWED_TAGS = frozenset(
    {
        "p",
        "div",
        "br",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "ul",
        "ol",
        "li",
        "blockquote",
        "code",
        "pre",
        "a",
        # Preserved from .docx tables.
        "table",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "th",
        "td",
    }
)
ALLOWED_ATTRIBUTES = {"a": {"href"}}
ALLOWED_URL_SCHEMES = {"http", "https", "mailto"}
CLEAN_CONTENT_TAGS = {"script", "style"}

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")


class DocxConversionError(ValueError):
    """Raised when an uploaded .docx file cannot be parsed."""


def sanitize_html(value: str) -> str:
    """Reduce HTML to the editor's allowlist.

    Only the tags in ``ALLOWED_TAGS`` survive, the only allowed attribute is
    ``href`` on ``<a>`` (http/https/mailto only), links gain
    ``rel="noopener noreferrer"``, and script/style elements are removed
    together with their contents. Everything else is stripped.
    """
    return nh3.clean(
        value,
        tags=set(ALLOWED_TAGS),
        attributes={"a": set(ALLOWED_ATTRIBUTES["a"])},
        url_schemes=set(ALLOWED_URL_SCHEMES),
        url_relative="deny",
        link_rel="noopener noreferrer",
        clean_content_tags=set(CLEAN_CONTENT_TAGS),
        strip_comments=True,
    )


def text_to_html(text: str) -> str:
    """Convert plain text into escaped paragraphs.

    Blank lines separate paragraphs, single newlines become ``<br>``, and all
    HTML metacharacters are escaped. The result is passed through the
    sanitizer as a final safety net.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    parts: list[str] = []
    for block in _PARAGRAPH_BREAK.split(normalized):
        block = block.strip("\n")
        if not block.strip():
            continue
        escaped = html.escape(block.strip(), quote=False)
        parts.append(f"<p>{escaped.replace(chr(10), '<br>')}</p>")
    return sanitize_html("".join(parts))


def markdown_to_html(text: str) -> str:
    """Convert Markdown to HTML and pass the result through the sanitizer."""
    rendered = markdown_lib.markdown(text, extensions=["fenced_code", "sane_lists"])
    return sanitize_html(rendered)


def docx_to_html(data: bytes) -> str:
    """Convert a .docx file to sanitized HTML.

    Headings, paragraphs, emphasis, underline, lists and tables are preserved;
    images are dropped because the editor has no image support (and the
    sanitizer would strip them anyway). Malformed input raises
    ``DocxConversionError``.
    """

    def _drop_image(image):  # mammoth image-converter callback
        return []

    try:
        result = mammoth.convert_to_html(
            io.BytesIO(data),
            style_map="u => u",
            convert_image=_drop_image,
        )
    except Exception as exc:  # mammoth surfaces zip/XML errors from several layers
        raise DocxConversionError("Could not read the .docx file.") from exc
    return sanitize_html(result.value)
