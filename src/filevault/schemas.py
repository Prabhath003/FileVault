"""Request and response models for the public API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# ------------------------------------------------------------------ auth / users
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class UserOut(ORMModel):
    id: str
    email: str
    is_active: bool
    is_admin: bool
    quota_bytes: int
    used_bytes: int
    created_at: datetime


class AdminUserUpdate(BaseModel):
    is_active: bool | None = None
    is_admin: bool | None = None
    quota_bytes: int | None = Field(default=None, ge=0)


# ------------------------------------------------------------------ files
class FileVersionOut(ORMModel):
    id: str
    number: int
    size: int
    sha256: str
    created_at: datetime


class FileOut(ORMModel):
    id: str
    name: str
    folder: str
    content_type: str
    size: int
    sha256: str
    version: int
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class FileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    folder: str | None = Field(default=None, min_length=1, max_length=1024)


class FolderListing(BaseModel):
    folder: str
    subfolders: list[str]


# ------------------------------------------------------------------ shares
class ShareCreate(BaseModel):
    expires_in_seconds: int | None = Field(default=24 * 3600, gt=0)
    max_downloads: int | None = Field(default=None, gt=0)
    password: str | None = Field(default=None, min_length=4, max_length=1024)


class ShareOut(ORMModel):
    id: str
    file_id: str
    expires_at: datetime | None
    max_downloads: int | None
    download_count: int
    has_password: bool
    revoked_at: datetime | None
    created_at: datetime


class ShareCreated(ShareOut):
    token: str
    url: str


class PublicShareOut(BaseModel):
    name: str
    size: int
    content_type: str
    sha256: str
    expires_at: datetime | None
    requires_password: bool


# ------------------------------------------------------------------ admin
class AuditEventOut(ORMModel):
    id: int
    user_id: str | None
    action: str
    target_type: str | None
    target_id: str | None
    ip_address: str | None
    request_id: str | None
    details: dict[str, Any]
    created_at: datetime


class StatsOut(BaseModel):
    users: int
    files: int
    versions: int
    stored_bytes: int
    active_shares: int


class HealthOut(BaseModel):
    status: str
    version: str
    checks: dict[str, str] = Field(default_factory=dict)
