"""Application configuration, loaded from environment variables (prefix ``FILEVAULT_``)."""

from __future__ import annotations

import base64
import binascii
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

MASTER_KEY_BYTES = 32


class StorageBackend(StrEnum):
    LOCAL = "local"
    S3 = "s3"


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


def parse_master_keys(raw: str) -> dict[str, bytes]:
    """Parse ``"id1:base64key,id2:base64key"`` into ``{id: key_bytes}``."""
    keys: dict[str, bytes] = {}
    for entry in filter(None, (part.strip() for part in raw.split(","))):
        key_id, sep, encoded = entry.partition(":")
        key_id = key_id.strip()
        if not sep or not key_id or not encoded:
            raise ValueError("master keys must be formatted as '<id>:<base64-key>'")
        try:
            key = base64.b64decode(encoded.strip(), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"master key {key_id!r} is not valid base64") from exc
        if len(key) != MASTER_KEY_BYTES:
            raise ValueError(f"master key {key_id!r} must decode to {MASTER_KEY_BYTES} bytes")
        if key_id in keys:
            raise ValueError(f"duplicate master key id {key_id!r}")
        keys[key_id] = key
    return keys


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FILEVAULT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- general
    environment: Environment = Environment.DEVELOPMENT
    app_name: str = "FileVault"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = True
    public_base_url: str = "http://localhost:8000"
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    docs_enabled: bool = True
    metrics_enabled: bool = True
    ui_enabled: bool = True
    trusted_proxies: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # ---- database
    database_url: str = "sqlite:///./data/filevault.db"
    database_echo: bool = False
    database_pool_size: int = Field(default=10, ge=1)
    database_max_overflow: int = Field(default=20, ge=0)

    # ---- security
    secret_key: SecretStr = SecretStr("")
    master_keys: SecretStr = SecretStr("")
    active_master_key_id: str = ""
    access_token_ttl_seconds: int = Field(default=900, gt=0)
    refresh_token_ttl_seconds: int = Field(default=7 * 24 * 3600, gt=0)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    allow_registration: bool = True
    password_min_length: int = Field(default=12, ge=8)
    auth_rate_limit_per_minute: int = Field(default=10, ge=0)

    # ---- files
    max_upload_bytes: int = Field(default=5 * 1024**3, gt=0)
    default_quota_bytes: int = Field(default=10 * 1024**3, ge=0)
    encryption_chunk_bytes: int = Field(default=64 * 1024, ge=1024, le=16 * 1024 * 1024)
    trash_retention_days: int = Field(default=30, ge=0)
    audit_retention_days: int = Field(default=365, ge=0)
    max_versions_per_file: int = Field(default=20, ge=1)
    share_max_ttl_seconds: int = Field(default=30 * 24 * 3600, gt=0)

    # ---- storage
    storage_backend: StorageBackend = StorageBackend.LOCAL
    storage_local_path: Path = Path("./data/blobs")
    s3_bucket: str = ""
    s3_prefix: str = "filevault/"
    s3_region: str | None = None
    s3_endpoint_url: str | None = None

    @field_validator("cors_origins", "trusted_proxies", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("public_base_url")
    @classmethod
    def _strip_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def _validate(self) -> Settings:
        if len(self.secret_key.get_secret_value()) < 32:
            raise ValueError(
                "FILEVAULT_SECRET_KEY must be set to at least 32 characters "
                "(generate one with `filevault generate-secret`)"
            )
        keys = parse_master_keys(self.master_keys.get_secret_value())
        if not keys:
            raise ValueError(
                "FILEVAULT_MASTER_KEYS must contain at least one key "
                "(generate one with `filevault generate-key`)"
            )
        if not self.active_master_key_id:
            if len(keys) != 1:
                raise ValueError(
                    "FILEVAULT_ACTIVE_MASTER_KEY_ID is required when several master keys exist"
                )
            self.active_master_key_id = next(iter(keys))
        if self.active_master_key_id not in keys:
            raise ValueError("FILEVAULT_ACTIVE_MASTER_KEY_ID does not match any master key")
        if self.storage_backend is StorageBackend.S3 and not self.s3_bucket:
            raise ValueError("FILEVAULT_S3_BUCKET is required when the S3 backend is selected")
        return self

    def parsed_master_keys(self) -> dict[str, bytes]:
        return parse_master_keys(self.master_keys.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
