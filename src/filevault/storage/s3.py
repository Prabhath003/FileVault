"""Amazon S3 (and S3-compatible, e.g. MinIO) storage backend."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from filevault.storage.base import BlobNotFoundError, StorageBackend


class S3Storage(StorageBackend):
    name = "s3"

    def __init__(
        self,
        bucket: str,
        prefix: str = "",
        region: str | None = None,
        endpoint_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        if client is None:
            try:
                import boto3
            except ImportError as exc:  # pragma: no cover - depends on install extras
                raise RuntimeError(
                    "the S3 backend requires boto3: pip install 'filevault[s3]'"
                ) from exc
            client = boto3.client("s3", region_name=region, endpoint_url=endpoint_url)
        self._client = client
        self.bucket = bucket
        self.prefix = prefix

    def _key(self, key: str) -> str:
        return f"{self.prefix}{key}"

    @staticmethod
    def _is_not_found(exc: Exception) -> bool:
        response = getattr(exc, "response", None) or {}
        code = str(response.get("Error", {}).get("Code", ""))
        return code in {"404", "NoSuchKey", "NotFound"}

    def put_file(self, key: str, source: Path) -> None:
        # upload_file transparently switches to multipart upload for large objects.
        self._client.upload_file(str(source), self.bucket, self._key(key))

    def open(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=self._key(key))
        except Exception as exc:
            if self._is_not_found(exc):
                raise BlobNotFoundError(key) from exc
            raise
        body = response["Body"]
        return self._iterate(body, chunk_size)

    @staticmethod
    def _iterate(body: Any, chunk_size: int) -> Iterator[bytes]:
        try:
            yield from body.iter_chunks(chunk_size)
        finally:
            body.close()

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self.bucket, Key=self._key(key))

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self.bucket, Key=self._key(key))
        except Exception as exc:
            if self._is_not_found(exc):
                return False
            raise
        return True

    def check(self) -> None:
        self._client.head_bucket(Bucket=self.bucket)
