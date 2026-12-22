"""HTTP routes for health, users, documents, sharing, versions, PDF export and uploads."""
from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from .config import (
    DEFAULT_TITLE,
    MAX_CONTENT_BYTES,
    MAX_TITLE_LENGTH,
    MAX_UPLOAD_BYTES,
    MAX_VERSIONS_PER_DOCUMENT,
)
from .database import utcnow
from .deps import get_current_user, get_db
from .html_utils import (
    DocxConversionError,
    docx_to_html,
    markdown_to_html,
    sanitize_html,
    text_to_html,
)
from .models import Document, DocumentShare, DocumentVersion, User
from .pdf_utils import PdfGenerationError, document_to_pdf
from .schemas import (
    Detail,
    DocumentCreate,
    DocumentListOut,
    DocumentUpdate,
    HealthOut,
    ShareCreate,
    ShareListOut,
    ShareOut,
    Summary,
    UserOut,
    VersionDetail,
    VersionListOut,
    VersionSummary,
    iso_utc,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

ALLOWED_UPLOAD_EXTENSIONS = {".txt", ".md", ".docx"}
_MAX_CONTENT_LABEL = f"{MAX_CONTENT_BYTES // (1024 * 1024)} MB"
_MAX_UPLOAD_LABEL = f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB"


# --------------------------------------------------------------------------- #
# Serialization helpers
# --------------------------------------------------------------------------- #


def _user_out(user: User) -> UserOut:
    return UserOut.model_validate(user)


def _summary(doc: Document, access: str) -> Summary:
    return Summary(
        id=doc.id,
        title=doc.title,
        owner=_user_out(doc.owner),
        access=access,
        created_at=iso_utc(doc.created_at),
        updated_at=iso_utc(doc.updated_at),
    )


def _shares_for(db: Session, document_id: int) -> list[ShareOut]:
    shares = db.scalars(
        select(DocumentShare)
        .where(DocumentShare.document_id == document_id)
        .options(joinedload(DocumentShare.shared_with))
        .order_by(DocumentShare.shared_with_user_id, DocumentShare.id)
    ).all()
    return [
        ShareOut(user=_user_out(share.shared_with), permission=share.permission)
        for share in shares
    ]


def _detail(db: Session, doc: Document, access: str) -> Detail:
    """Build a Detail; share entries are only exposed to the owner."""
    summary = _summary(doc, access)
    return Detail(
        **summary.model_dump(),
        content=doc.content,
        shares=_shares_for(db, doc.id) if access == "owner" else [],
    )


def _version_summary(version: DocumentVersion) -> VersionSummary:
    return VersionSummary(
        id=version.id,
        document_id=version.document_id,
        title=version.title,
        created_by=_user_out(version.created_by) if version.created_by is not None else None,
        created_at=iso_utc(version.created_at),
    )


def _add_version(db: Session, doc: Document, author: User) -> None:
    """Append a snapshot of the document's current state and prune old ones."""
    db.add(
        DocumentVersion(
            document_id=doc.id,
            title=doc.title,
            content=doc.content,
            created_by_id=author.id,
            created_at=utcnow(),
        )
    )
    db.flush()
    stale_ids = db.scalars(
        select(DocumentVersion.id)
        .where(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.id.desc())
        .offset(MAX_VERSIONS_PER_DOCUMENT)
    ).all()
    if stale_ids:
        db.execute(
            delete(DocumentVersion)
            .where(DocumentVersion.id.in_(stale_ids))
            .execution_options(synchronize_session=False)
        )


# --------------------------------------------------------------------------- #
# Lookup / permission helpers
# --------------------------------------------------------------------------- #


def _get_document(db: Session, doc_id: int) -> Document | None:
    return (
        db.scalars(
            select(Document).where(Document.id == doc_id).options(joinedload(Document.owner))
        )
        .unique()
        .one_or_none()
    )


def _access_level(db: Session, doc: Document, user: User) -> str | None:
    """Return "owner", "read" or "write"; None if the user has no relationship."""
    if doc.owner_id == user.id:
        return "owner"
    return db.scalar(
        select(DocumentShare.permission).where(
            DocumentShare.document_id == doc.id,
            DocumentShare.shared_with_user_id == user.id,
        )
    )


def _resolve_document(db: Session, doc_id: int, user: User) -> tuple[Document, str]:
    """Load a document for the caller.

    A missing document and a document the caller has no relationship with are
    indistinguishable (both 404) so the API does not leak document existence.
    Callers with a relationship but too little permission get 403 from the
    route-specific checks after this returns.
    """
    doc = _get_document(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    access = _access_level(db, doc, user)
    if access is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return doc, access


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _clean_filename(filename: str | None) -> str:
    """Keep only the final path component of a client-supplied filename."""
    return (filename or "").replace("\\", "/").rsplit("/", 1)[-1]


def _upload_title(form_title: str | None, filename: str) -> str:
    """Resolve the title of an uploaded document.

    An explicit, non-blank title wins; otherwise the filename stem is used
    (trimmed to 200 characters), falling back to "Untitled document".
    """
    candidate = (form_title or "").strip()
    if candidate:
        if len(candidate) > MAX_TITLE_LENGTH:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Title must be between 1 and {MAX_TITLE_LENGTH} characters "
                    "after trimming whitespace."
                ),
            )
        return candidate
    stem = Path(filename).stem.strip()
    return stem[:MAX_TITLE_LENGTH].strip() or DEFAULT_TITLE


_PDF_FILENAME_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _pdf_filename(title: str) -> str:
    """Build a safe ASCII ``*.pdf`` filename from a document title.

    The result only contains ASCII letters, digits, dots, dashes and
    underscores, so it can never inject a header break or a quote into the
    Content-Disposition header. A title with no usable characters falls back
    to ``document.pdf``.
    """
    ascii_title = (
        unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode("ascii")
    )
    stem = _PDF_FILENAME_UNSAFE.sub("-", ascii_title)
    stem = re.sub(r"-{2,}", "-", stem).strip("-._")[:80].strip("-._")
    return f"{stem or 'document'}.pdf"


# --------------------------------------------------------------------------- #
# Public routes
# --------------------------------------------------------------------------- #


@router.get("/health", response_model=HealthOut)
def read_health() -> HealthOut:
    return HealthOut(status="ok")


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)) -> list[UserOut]:
    users = db.scalars(select(User).order_by(User.id)).all()
    return [_user_out(user) for user in users]


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #


@router.get("/documents", response_model=DocumentListOut)
def list_documents(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> DocumentListOut:
    owned_docs = (
        db.scalars(
            select(Document)
            .where(Document.owner_id == user.id)
            .options(joinedload(Document.owner))
            .order_by(Document.updated_at.desc(), Document.id.desc())
        )
        .unique()
        .all()
    )
    shared_rows = (
        db.execute(
            select(Document, DocumentShare.permission)
            .join(DocumentShare, DocumentShare.document_id == Document.id)
            .where(
                DocumentShare.shared_with_user_id == user.id,
                Document.owner_id != user.id,
            )
            .options(joinedload(Document.owner))
            .order_by(Document.updated_at.desc(), Document.id.desc())
        )
        .unique()
        .all()
    )
    return DocumentListOut(
        owned=[_summary(doc, "owner") for doc in owned_docs],
        shared=[_summary(doc, permission) for doc, permission in shared_rows],
    )


@router.post("/documents", response_model=Detail, status_code=status.HTTP_201_CREATED)
def create_document(
    payload: DocumentCreate | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Detail:
    payload = payload or DocumentCreate()
    content = payload.content or ""
    if len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Content exceeds the {_MAX_CONTENT_LABEL} limit.",
        )
    now = utcnow()
    doc = Document(
        owner_id=user.id,
        title=payload.title or DEFAULT_TITLE,
        content=sanitize_html(content),
        created_at=now,
        updated_at=now,
    )
    db.add(doc)
    db.flush()
    _add_version(db, doc, user)
    db.commit()
    created = _get_document(db, doc.id)
    assert created is not None  # just committed
    return _detail(db, created, "owner")


# Declared before "/documents/{doc_id}" so "upload" is not parsed as a document id.
@router.post("/documents/upload", response_model=Detail, status_code=status.HTTP_201_CREATED)
def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Detail:
    filename = _clean_filename(file.filename)
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Only .txt, .md and .docx files are supported.",
        )
    doc_title = _upload_title(title, filename)

    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {_MAX_UPLOAD_LABEL} limit.",
        )
    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="The uploaded file is empty."
        )
    if suffix == ".docx":
        try:
            content = docx_to_html(data)
        except DocxConversionError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File is not a valid .docx document.",
            ) from None
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="File is not valid UTF-8 text."
            ) from None
        if text.startswith("\ufeff"):
            text = text[1:]
        content = text_to_html(text) if suffix == ".txt" else markdown_to_html(text)
    now = utcnow()
    doc = Document(
        owner_id=user.id,
        title=doc_title,
        content=content,
        created_at=now,
        updated_at=now,
    )
    db.add(doc)
    db.flush()
    _add_version(db, doc, user)
    db.commit()
    created = _get_document(db, doc.id)
    assert created is not None  # just committed
    return _detail(db, created, "owner")


@router.get("/documents/{doc_id}", response_model=Detail)
def get_document(
    doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> Detail:
    doc, access = _resolve_document(db, doc_id, user)
    return _detail(db, doc, access)


@router.patch("/documents/{doc_id}", response_model=Detail)
def update_document(
    doc_id: int,
    payload: DocumentUpdate | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Detail:
    doc, access = _resolve_document(db, doc_id, user)
    if access == "read":
        raise _forbidden("You only have read access to this document.")
    if payload is None or (payload.title is None and payload.content is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields to update. Provide at least one of 'title' or 'content'.",
        )
    if (
        payload.content is not None
        and len(payload.content.encode("utf-8")) > MAX_CONTENT_BYTES
    ):
        raise HTTPException(
            status_code=413,
            detail=f"Content exceeds the {_MAX_CONTENT_LABEL} limit.",
        )
    new_title = payload.title if payload.title is not None else doc.title
    new_content = sanitize_html(payload.content) if payload.content is not None else doc.content
    changed = new_title != doc.title or new_content != doc.content
    doc.title = new_title
    doc.content = new_content
    doc.updated_at = utcnow()
    if changed:
        # Snapshot the new state only when title or sanitized content differs.
        _add_version(db, doc, user)
    db.commit()
    return _detail(db, doc, access)


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> Response:
    doc, access = _resolve_document(db, doc_id, user)
    if access != "owner":
        raise _forbidden("Only the owner can delete this document.")
    db.delete(doc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- #
# Version history
# --------------------------------------------------------------------------- #


def _get_version(db: Session, doc_id: int, version_id: int) -> DocumentVersion:
    version = (
        db.scalars(
            select(DocumentVersion)
            .where(
                DocumentVersion.id == version_id,
                DocumentVersion.document_id == doc_id,
            )
            .options(joinedload(DocumentVersion.created_by))
        )
        .unique()
        .one_or_none()
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")
    return version


@router.get("/documents/{doc_id}/versions", response_model=VersionListOut)
def list_versions(
    doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> VersionListOut:
    doc, _access = _resolve_document(db, doc_id, user)
    versions = (
        db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == doc.id)
            .options(joinedload(DocumentVersion.created_by))
            .order_by(DocumentVersion.id.desc())
        )
        .unique()
        .all()
    )
    return VersionListOut(versions=[_version_summary(version) for version in versions])


@router.get("/documents/{doc_id}/versions/{version_id}", response_model=VersionDetail)
def get_version(
    doc_id: int,
    version_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> VersionDetail:
    doc, _access = _resolve_document(db, doc_id, user)
    version = _get_version(db, doc.id, version_id)
    summary = _version_summary(version)
    return VersionDetail(**summary.model_dump(), content=version.content)


@router.post("/documents/{doc_id}/versions/{version_id}/restore", response_model=Detail)
def restore_version(
    doc_id: int,
    version_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Detail:
    doc, access = _resolve_document(db, doc_id, user)
    if access == "read":
        raise _forbidden("You only have read access to this document.")
    version = _get_version(db, doc.id, version_id)
    doc.title = version.title
    doc.content = version.content
    doc.updated_at = utcnow()
    # A restore always appends a snapshot, even when the content is unchanged.
    _add_version(db, doc, user)
    db.commit()
    return _detail(db, doc, access)


# --------------------------------------------------------------------------- #
# PDF export
# --------------------------------------------------------------------------- #


@router.get("/documents/{doc_id}/export/pdf")
def export_document_pdf(
    doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> Response:
    doc, _access = _resolve_document(db, doc_id, user)
    try:
        pdf = document_to_pdf(doc.title, doc.content)
    except PdfGenerationError:
        logger.exception("PDF generation failed for document %s", doc.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not generate PDF.",
        ) from None
    except Exception:
        logger.exception("Unexpected PDF generation failure for document %s", doc.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not generate PDF.",
        ) from None
    filename = _pdf_filename(doc.title)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --------------------------------------------------------------------------- #
# Sharing
# --------------------------------------------------------------------------- #


@router.post("/documents/{doc_id}/share", response_model=ShareListOut)
def share_document(
    doc_id: int,
    payload: ShareCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ShareListOut:
    doc, access = _resolve_document(db, doc_id, user)
    if access != "owner":
        raise _forbidden("Only the owner can share this document.")
    target = db.scalar(select(User).where(User.email == payload.email))
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No user found with email '{payload.email}'.",
        )
    if target.id == doc.owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot share a document with yourself.",
        )
    share = db.scalar(
        select(DocumentShare).where(
            DocumentShare.document_id == doc.id,
            DocumentShare.shared_with_user_id == target.id,
        )
    )
    if share is None:
        db.add(
            DocumentShare(
                document_id=doc.id,
                shared_with_user_id=target.id,
                permission=payload.permission,
            )
        )
    else:
        share.permission = payload.permission
    db.commit()
    return ShareListOut(shares=_shares_for(db, doc.id))


@router.delete("/documents/{doc_id}/share/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_share(
    doc_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    doc, access = _resolve_document(db, doc_id, user)
    if access != "owner":
        raise _forbidden("Only the owner can manage sharing for this document.")
    share = db.scalar(
        select(DocumentShare).where(
            DocumentShare.document_id == doc.id,
            DocumentShare.shared_with_user_id == user_id,
        )
    )
    if share is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share not found.")
    db.delete(share)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
