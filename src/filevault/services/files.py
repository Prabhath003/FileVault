"""File upload, download, versioning, trash and key rotation."""

from __future__ import annotations

import hashlib
import logging
import os
import posixpath
import tempfile
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from filevault.container import Container
from filevault.errors import (
    ConflictError,
    IntegrityFailureError,
    NotFoundError,
    PayloadTooLargeError,
    QuotaExceededError,
    StreamCorruptedError,
    ValidationFailedError,
)
from filevault.models import File, FileVersion, User, new_id
from filevault.security.crypto import CryptoError, WrappedKey, decrypt_stream, encrypt_stream
from filevault.services import audit
from filevault.storage import BlobNotFoundError

log = logging.getLogger(__name__)

_FORBIDDEN_NAME_CHARS = set("/\\\x00")


def clean_name(name: str) -> str:
    name = name.strip()
    if not name or name in {".", ".."} or _FORBIDDEN_NAME_CHARS & set(name):
        raise ValidationFailedError("invalid file name")
    if len(name) > 255 or any(ord(ch) < 32 for ch in name):
        raise ValidationFailedError("invalid file name")
    return name


def clean_folder(folder: str) -> str:
    if "\x00" in folder or "\\" in folder:
        raise ValidationFailedError("invalid folder path")
    normalized = posixpath.normpath("/" + folder.strip().lstrip("/"))
    if normalized.startswith("//"):
        normalized = normalized[1:]
    if len(normalized) > 1024:
        raise ValidationFailedError("folder path too long")
    return normalized


class FileService:
    def __init__(self, container: Container) -> None:
        self.c = container

    # ------------------------------------------------------------ queries
    def get(
        self, session: Session, user: User, file_id: str, *, include_deleted: bool = False
    ) -> File:
        file = session.get(File, file_id)
        if file is None or file.owner_id != user.id or (file.deleted_at and not include_deleted):
            raise NotFoundError("file not found")
        return file

    def list_files(
        self,
        session: Session,
        user: User,
        *,
        folder: str | None = None,
        query: str | None = None,
        trashed: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[File], int]:
        conditions = [File.owner_id == user.id]
        conditions.append(File.deleted_at.is_not(None) if trashed else File.deleted_at.is_(None))
        if folder is not None:
            conditions.append(File.folder == clean_folder(folder))
        if query:
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append(File.name.ilike(f"%{escaped}%", escape="\\"))
        total = session.scalar(select(func.count()).select_from(File).where(*conditions)) or 0
        rows = session.scalars(
            select(File).where(*conditions).order_by(File.name, File.id).limit(limit).offset(offset)
        ).all()
        return list(rows), total

    def subfolders(self, session: Session, user: User, folder: str) -> list[str]:
        base = clean_folder(folder)
        prefix = base if base.endswith("/") else base + "/"
        folders = session.scalars(
            select(File.folder)
            .where(
                File.owner_id == user.id, File.deleted_at.is_(None), File.folder.like(f"{prefix}%")
            )
            .distinct()
        ).all()
        children = {prefix + f[len(prefix) :].split("/", 1)[0] for f in folders if f != base}
        return sorted(children)

    # ------------------------------------------------------------ upload
    def upload(
        self,
        session: Session,
        user: User,
        *,
        name: str,
        folder: str,
        content_type: str,
        stream: Iterable[bytes],
        file: File | None = None,
        ip: str | None = None,
    ) -> File:
        """Store ``stream`` as a new file, or as a new version of ``file``."""
        settings = self.c.settings
        name = clean_name(name) if file is None else file.name
        folder = clean_folder(folder) if file is None else file.folder
        data_key = self.c.keyring.generate_data_key()
        storage_key = f"{user.id[:8]}/{new_id()}"

        sha = hashlib.sha256()
        size = 0

        def plaintext() -> Iterator[bytes]:
            nonlocal size
            for block in stream:
                size += len(block)
                if size > settings.max_upload_bytes:
                    raise PayloadTooLargeError(
                        f"upload exceeds the maximum of {settings.max_upload_bytes} bytes"
                    )
                sha.update(block)
                yield block

        fd, tmp_name = tempfile.mkstemp(prefix="filevault-upload-")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as out:
                for chunk in encrypt_stream(data_key, plaintext(), settings.encryption_chunk_bytes):
                    out.write(chunk)
            self._reserve_quota(session, user, size)
            try:
                self.c.storage.put_file(storage_key, tmp)
            except BaseException:
                self._release_quota(session, user.id, size)
                raise
        finally:
            tmp.unlink(missing_ok=True)

        try:
            return self._record_version(
                session,
                user,
                file,
                name=name,
                folder=folder,
                content_type=content_type,
                size=size,
                sha256=sha.hexdigest(),
                storage_key=storage_key,
                data_key=data_key,
                ip=ip,
            )
        except BaseException as exc:
            # The blob is already stored but its metadata will not be committed: remove it so
            # failures never leave unreferenced ciphertext behind (the transaction, including
            # the quota reservation, is rolled back by the session dependency).
            self._delete_blob(storage_key)
            if isinstance(exc, IntegrityError):
                raise ConflictError("the file was modified concurrently; retry the upload") from exc
            raise

    def _record_version(
        self,
        session: Session,
        user: User,
        file: File | None,
        *,
        name: str,
        folder: str,
        content_type: str,
        size: int,
        sha256: str,
        storage_key: str,
        data_key: bytes,
        ip: str | None,
    ) -> File:
        wrapped = self.c.keyring.wrap(data_key)
        if file is None:
            file = File(owner_id=user.id, name=name, folder=folder, content_type=content_type)
            session.add(file)
            session.flush()
            file.versions = []
        number = (file.versions[0].number + 1) if file.versions else 1
        version = FileVersion(
            file_id=file.id,
            number=number,
            size=size,
            sha256=sha256,
            storage_key=storage_key,
            wrapped_key=wrapped.ciphertext,
            master_key_id=wrapped.master_key_id,
        )
        session.add(version)
        file.versions.insert(0, version)
        file.content_type = content_type or file.content_type
        file.updated_at = datetime.now(UTC)
        session.flush()
        audit.record(
            session,
            "file.upload" if number == 1 else "file.new_version",
            user_id=user.id,
            target_type="file",
            target_id=file.id,
            ip_address=ip,
            details={"size": size, "version": number},
        )
        self._prune_versions(session, user, file)
        return file

    def _reserve_quota(self, session: Session, user: User, size: int) -> None:
        result = session.execute(
            update(User)
            .where(User.id == user.id, User.used_bytes + size <= User.quota_bytes)
            .values(used_bytes=User.used_bytes + size)
        )
        if cast("CursorResult[Any]", result).rowcount != 1:
            raise QuotaExceededError("storage quota exceeded")
        session.refresh(user)

    @staticmethod
    def _release_quota(session: Session, user_id: str, size: int) -> None:
        session.execute(
            update(User)
            .where(User.id == user_id)
            .values(used_bytes=func.max(User.used_bytes - size, 0))
        )

    def _prune_versions(self, session: Session, user: User, file: File) -> None:
        limit = self.c.settings.max_versions_per_file
        while len(file.versions) > limit:
            self._drop_version(session, user.id, file, file.versions[-1])

    def _drop_version(
        self, session: Session, user_id: str, file: File, version: FileVersion
    ) -> None:
        file.versions.remove(version)
        self._release_quota(session, user_id, version.size)
        self._delete_blob(version.storage_key)
        session.delete(version)

    def _delete_blob(self, key: str) -> None:
        try:
            self.c.storage.delete(key)
        except Exception:  # best effort; orphaned blobs are reported by `filevault verify`
            log.exception("failed to delete blob", extra={"storage_key": key})

    # ------------------------------------------------------------ download
    def open_version(self, version: FileVersion) -> Iterator[bytes]:
        """Decrypt and stream a version. Integrity is verified as the stream is consumed."""
        wrapped = WrappedKey(version.master_key_id, version.wrapped_key)
        try:
            data_key = self.c.keyring.unwrap(wrapped)
            ciphertext = self.c.storage.open(version.storage_key)
        except (CryptoError, BlobNotFoundError) as exc:
            log.error("cannot open version", extra={"version_id": version.id, "error": str(exc)})
            raise IntegrityFailureError("stored file could not be read") from exc
        return self._decrypt(data_key, ciphertext, version)

    @staticmethod
    def _decrypt(
        data_key: bytes, ciphertext: Iterator[bytes], version: FileVersion
    ) -> Iterator[bytes]:
        try:
            yield from decrypt_stream(data_key, ciphertext)
        except CryptoError as exc:
            log.error("integrity failure", extra={"version_id": version.id, "error": str(exc)})
            raise StreamCorruptedError(version.id) from exc
        finally:
            # Release the storage handle deterministically, also on abort or client disconnect.
            close = getattr(ciphertext, "close", None)
            if close is not None:
                close()

    def version_of(self, file: File, number: int | None) -> FileVersion:
        if number is None:
            return file.current_version
        for version in file.versions:
            if version.number == number:
                return version
        raise NotFoundError("version not found")

    # ------------------------------------------------------------ mutate
    def update(
        self,
        session: Session,
        user: User,
        file: File,
        *,
        name: str | None,
        folder: str | None,
        ip: str | None,
    ) -> File:
        if name is not None:
            file.name = clean_name(name)
        if folder is not None:
            file.folder = clean_folder(folder)
        audit.record(
            session,
            "file.update",
            user_id=user.id,
            target_type="file",
            target_id=file.id,
            ip_address=ip,
        )
        return file

    def trash(self, session: Session, user: User, file: File, ip: str | None) -> None:
        file.deleted_at = datetime.now(UTC)
        audit.record(
            session,
            "file.trash",
            user_id=user.id,
            target_type="file",
            target_id=file.id,
            ip_address=ip,
        )

    def restore(self, session: Session, user: User, file: File, ip: str | None) -> None:
        file.deleted_at = None
        audit.record(
            session,
            "file.restore",
            user_id=user.id,
            target_type="file",
            target_id=file.id,
            ip_address=ip,
        )

    def purge(self, session: Session, user: User, file: File, ip: str | None = None) -> None:
        """Permanently delete a file, all its versions and their blobs."""
        for version in list(file.versions):
            self._release_quota(session, file.owner_id, version.size)
            self._delete_blob(version.storage_key)
        audit.record(
            session,
            "file.purge",
            user_id=user.id,
            target_type="file",
            target_id=file.id,
            ip_address=ip,
        )
        session.delete(file)

    def purge_expired_trash(self, session: Session) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=self.c.settings.trash_retention_days)
        expired = session.scalars(
            select(File).where(File.deleted_at.is_not(None), File.deleted_at <= cutoff)
        ).all()
        for file in expired:
            owner = session.get(User, file.owner_id)
            if owner is not None:
                self.purge(session, owner, file)
        return len(expired)

    # ------------------------------------------------------------ maintenance
    def rotate_keys(self, session: Session) -> int:
        """Re-wrap every data key that is not under the active master key."""
        active = self.c.keyring.active_key_id
        versions = session.scalars(
            select(FileVersion).where(FileVersion.master_key_id != active)
        ).all()
        for version in versions:
            new = self.c.keyring.rewrap(WrappedKey(version.master_key_id, version.wrapped_key))
            version.wrapped_key, version.master_key_id = new.ciphertext, new.master_key_id
        return len(versions)

    def verify_integrity(self, session: Session, *, limit: int | None = None) -> list[str]:
        """Fully decrypt stored versions and compare checksums. Returns problem descriptions."""
        problems: list[str] = []
        query = select(FileVersion).order_by(FileVersion.created_at)
        if limit:
            query = query.limit(limit)
        for version in session.scalars(query):
            try:
                sha = hashlib.sha256()
                total = 0
                for block in self.open_version(version):
                    sha.update(block)
                    total += len(block)
            except IntegrityFailureError as exc:
                problems.append(f"{version.id}: {exc.message}")
                continue
            except StreamCorruptedError:
                problems.append(f"{version.id}: ciphertext failed authentication")
                continue
            if sha.hexdigest() != version.sha256 or total != version.size:
                problems.append(f"{version.id}: checksum or size mismatch")
        return problems

    def storage_stats(self, session: Session) -> dict[str, int]:
        users = session.scalar(select(func.count()).select_from(User)) or 0
        files = session.scalar(select(func.count()).select_from(File)) or 0
        versions = session.scalar(select(func.count()).select_from(FileVersion)) or 0
        stored = session.scalar(select(func.coalesce(func.sum(FileVersion.size), 0))) or 0
        return {"users": users, "files": files, "versions": versions, "stored_bytes": int(stored)}


__all__ = ["FileService", "clean_folder", "clean_name"]
