"""Pydantic request/response schemas and (de)serialization helpers."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import MAX_TITLE_LENGTH

Access = Literal["owner", "read", "write"]
Permission = Literal["read", "write"]

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def iso_utc(value: datetime) -> str:
    """Serialize a datetime as an ISO-8601 UTC string ending in 'Z'."""
    if value.tzinfo is None:  # SQLite hands back naive datetimes; they are stored as UTC.
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_title(value: str | None) -> str | None:
    """Trim a title and enforce 1..200 characters (None means "not provided")."""
    if value is None:
        return None
    title = value.strip()
    if not 1 <= len(title) <= MAX_TITLE_LENGTH:
        raise ValueError(
            f"Title must be between 1 and {MAX_TITLE_LENGTH} characters after trimming whitespace."
        )
    return title


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str


class ShareOut(BaseModel):
    user: UserOut
    permission: Permission


class ShareListOut(BaseModel):
    shares: list[ShareOut]


class Summary(BaseModel):
    id: int
    title: str
    owner: UserOut
    access: Access
    created_at: str
    updated_at: str


class Detail(Summary):
    content: str
    shares: list[ShareOut]


class DocumentListOut(BaseModel):
    owned: list[Summary]
    shared: list[Summary]


class VersionSummary(BaseModel):
    id: int
    document_id: int
    title: str
    created_by: UserOut | None
    created_at: str


class VersionDetail(VersionSummary):
    content: str


class VersionListOut(BaseModel):
    versions: list[VersionSummary]


class DocumentCreate(BaseModel):
    title: str | None = None
    content: str | None = None

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str | None) -> str | None:
        return normalize_title(value)


class DocumentUpdate(BaseModel):
    title: str | None = None
    content: str | None = None

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str | None) -> str | None:
        return normalize_title(value)


class ShareCreate(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    permission: Permission

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        email = value.strip().lower()
        if not EMAIL_PATTERN.match(email):
            raise ValueError("A valid email address is required.")
        return email


class HealthOut(BaseModel):
    status: str = "ok"
