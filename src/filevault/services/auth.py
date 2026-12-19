"""Registration, login, refresh-token rotation and password changes."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from filevault.container import Container
from filevault.errors import (
    AuthenticationError,
    ConflictError,
    PermissionDeniedError,
    ValidationFailedError,
)
from filevault.models import RefreshToken, User
from filevault.schemas import TokenPair
from filevault.security.passwords import hash_password, needs_rehash, verify_password
from filevault.security.tokens import TokenError
from filevault.services import audit


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_password_strength(password: str, min_length: int) -> None:
    if len(password) < min_length:
        raise ValidationFailedError(f"password must be at least {min_length} characters long")
    if password.lower() == password or password.upper() == password or password.isalpha():
        raise ValidationFailedError(
            "password must mix upper and lower case letters and include a digit or symbol"
        )


class AuthService:
    def __init__(self, container: Container) -> None:
        self.c = container

    # ------------------------------------------------------------ registration
    def register(self, session: Session, email: str, password: str, ip: str | None) -> User:
        email = normalize_email(email)
        first_user = session.scalar(select(func.count()).select_from(User)) == 0
        if not first_user and not self.c.settings.allow_registration:
            raise PermissionDeniedError("registration is disabled")
        validate_password_strength(password, self.c.settings.password_min_length)
        if session.scalar(select(User.id).where(User.email == email)):
            raise ConflictError("an account with this email already exists")
        user = User(
            email=email,
            password_hash=hash_password(password),
            quota_bytes=self.c.settings.default_quota_bytes,
            is_admin=first_user,  # the very first account bootstraps the administrator
        )
        session.add(user)
        session.flush()
        audit.record(session, "user.register", user_id=user.id, ip_address=ip)
        return user

    # ------------------------------------------------------------ login / tokens
    def login(self, session: Session, email: str, password: str, ip: str | None) -> TokenPair:
        user = session.scalar(select(User).where(User.email == normalize_email(email)))
        valid = verify_password(user.password_hash if user else None, password)
        if not user or not valid or not user.is_active:
            audit.record(
                session, "auth.login_failed", ip_address=ip, details={"email": email[:320]}
            )
            session.commit()  # keep the failure record even though we raise
            raise AuthenticationError("invalid email or password")
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        audit.record(session, "auth.login", user_id=user.id, ip_address=ip)
        return self._issue_pair(session, user.id)

    def _issue_pair(
        self, session: Session, user_id: str, family_id: str | None = None
    ) -> TokenPair:
        access, _ = self.c.tokens.create_access_token(user_id)
        refresh, claims = self.c.tokens.create_refresh_token(user_id, family_id)
        session.add(
            RefreshToken(
                id=claims.jti,
                user_id=user_id,
                family_id=str(claims.family_id),
                expires_at=claims.expires_at,
            )
        )
        return TokenPair(
            access_token=access,
            refresh_token=refresh,
            expires_in=int(self.c.tokens.access_ttl.total_seconds()),
        )

    def refresh(self, session: Session, refresh_token: str, ip: str | None) -> TokenPair:
        try:
            claims = self.c.tokens.decode(refresh_token, "refresh")
        except TokenError as exc:
            raise AuthenticationError("invalid refresh token") from exc
        record = session.get(RefreshToken, claims.jti)
        if record is None:
            raise AuthenticationError("invalid refresh token")
        if record.revoked_at is not None:
            # A rotated token was replayed: assume theft and kill the whole family.
            self._revoke_family(session, record.family_id)
            audit.record(session, "auth.refresh_reuse", user_id=record.user_id, ip_address=ip)
            session.commit()
            raise AuthenticationError("refresh token has been revoked")
        user = session.get(User, record.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("account is disabled")
        record.revoked_at = datetime.now(UTC)
        return self._issue_pair(session, user.id, record.family_id)

    def logout(self, session: Session, refresh_token: str) -> None:
        try:
            claims = self.c.tokens.decode(refresh_token, "refresh")
        except TokenError:
            return
        record = session.get(RefreshToken, claims.jti)
        if record is not None:
            self._revoke_family(session, record.family_id)

    @staticmethod
    def _revoke_family(session: Session, family_id: str) -> None:
        session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )

    def authenticate_access_token(self, session: Session, token: str) -> User:
        try:
            claims = self.c.tokens.decode(token, "access")
        except TokenError as exc:
            raise AuthenticationError("invalid or expired access token") from exc
        user = session.get(User, claims.subject)
        if user is None or not user.is_active:
            raise AuthenticationError("account not found or disabled")
        return user

    # ------------------------------------------------------------ password
    def change_password(
        self, session: Session, user: User, current: str, new: str, ip: str | None
    ) -> None:
        if not verify_password(user.password_hash, current):
            raise AuthenticationError("current password is incorrect")
        validate_password_strength(new, self.c.settings.password_min_length)
        user.password_hash = hash_password(new)
        # Sign out everywhere.
        session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        audit.record(session, "auth.password_change", user_id=user.id, ip_address=ip)
