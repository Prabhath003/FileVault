"""Pluggable blob storage backends."""

from __future__ import annotations

from filevault.config import Settings
from filevault.config import StorageBackend as BackendKind
from filevault.storage.base import BlobNotFoundError, StorageBackend
from filevault.storage.local import LocalStorage

__all__ = ["BlobNotFoundError", "LocalStorage", "StorageBackend", "build_storage"]


def build_storage(settings: Settings) -> StorageBackend:
    if settings.storage_backend is BackendKind.S3:
        from filevault.storage.s3 import S3Storage

        return S3Storage(
            bucket=settings.s3_bucket,
            prefix=settings.s3_prefix,
            region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url,
        )
    return LocalStorage(settings.storage_local_path)
