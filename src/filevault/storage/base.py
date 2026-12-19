"""Storage backend interface.

Backends only ever see opaque keys and *ciphertext*; encryption happens before data
reaches them, so a compromised bucket or disk leaks nothing but sizes.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from pathlib import Path


class BlobNotFoundError(Exception):
    pass


class StorageBackend(ABC):
    name: str

    @abstractmethod
    def put_file(self, key: str, source: Path) -> None:
        """Store the contents of local file ``source`` under ``key`` (atomically)."""

    @abstractmethod
    def open(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        """Yield the stored bytes for ``key``. Raises :class:`BlobNotFoundError`."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete ``key``. Deleting a missing key is not an error."""

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def check(self) -> None:
        """Raise if the backend is not reachable/writable (used by readiness probes)."""
