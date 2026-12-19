"""Public share links: expiring, optionally password protected and download limited."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from filevault.container import Container
from filevault.errors import AuthenticationError, GoneError, NotFoundError, ValidationFailedError
from filevault.models import File, ShareLink, User
from filevault.security.passwords import hash_password, verify_password
from filevault.security.tokens import generate_share_token, hash_share_token
from filevault.services import audit


class ShareService:
    def __init__(self, container: Container) -> None:
        self.c = container

    def create(
        self,
        session: Session,
        user: User,
        file: File,
        *,
        expires_in_seconds: int | None,
        max_downloads: int | None,
        password: str | None,
        ip: str | None,
    ) -> tuple[ShareLink, str]:
        ttl_cap = self.c.settings.share_max_ttl_seconds
        if expires_in_seconds is None or expires_in_seconds > ttl_cap:
            if expires_in_seconds is not None:
                raise ValidationFailedError(f"share links may live at most {ttl_cap} seconds")
            expires_in_seconds = ttl_cap  # "never expires" is capped by policy
        token = generate_share_token()
        share = ShareLink(
            file_id=file.id,
            created_by=user.id,
            token_hash=hash_share_token(token),
            password_hash=hash_password(password) if password else None,
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in_seconds),
            max_downloads=max_downloads,
        )
        session.add(share)
        session.flush()
        audit.record(
            session,
            "share.create",
            user_id=user.id,
            target_type="share",
            target_id=share.id,
            ip_address=ip,
        )
        return share, token

    def list_for_file(self, session: Session, user: User, file: File) -> list[ShareLink]:
        return list(
            session.scalars(
                select(ShareLink)
                .where(ShareLink.file_id == file.id, ShareLink.created_by == user.id)
                .order_by(ShareLink.created_at.desc())
            )
        )

    def revoke(self, session: Session, user: User, share_id: str, ip: str | None) -> None:
        share = session.get(ShareLink, share_id)
        if share is None or share.created_by != user.id:
            raise NotFoundError("share not found")
        share.revoked_at = share.revoked_at or datetime.now(UTC)
        audit.record(
            session,
            "share.revoke",
            user_id=user.id,
            target_type="share",
            target_id=share.id,
            ip_address=ip,
        )

    # ------------------------------------------------------------ public access
    def resolve(self, session: Session, token: str) -> ShareLink:
        share = session.scalar(
            select(ShareLink).where(ShareLink.token_hash == hash_share_token(token))
        )
        if share is None or share.file.deleted_at is not None:
            raise NotFoundError("share not found")
        if share.revoked_at is not None:
            raise GoneError("this share link has been revoked")
        if share.expires_at is not None and share.expires_at <= datetime.now(UTC):
            raise GoneError("this share link has expired")
        if share.max_downloads is not None and share.download_count >= share.max_downloads:
            raise GoneError("this share link has reached its download limit")
        return share

    @staticmethod
    def check_password(share: ShareLink, password: str | None) -> None:
        if share.password_hash is None:
            return
        if not password or not verify_password(share.password_hash, password):
            raise AuthenticationError("a valid share password is required")

    def consume(self, session: Session, share: ShareLink, ip: str | None) -> None:
        """Atomically count a download, refusing if the limit was just reached."""
        condition = [ShareLink.id == share.id]
        if share.max_downloads is not None:
            condition.append(ShareLink.download_count < share.max_downloads)
        result = session.execute(
            update(ShareLink).where(*condition).values(download_count=ShareLink.download_count + 1)
        )
        if cast("CursorResult[Any]", result).rowcount != 1:
            raise GoneError("this share link has reached its download limit")
        audit.record(
            session, "share.download", target_type="share", target_id=share.id, ip_address=ip
        )
