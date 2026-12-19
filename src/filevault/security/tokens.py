"""JWT access/refresh tokens and opaque share-link tokens."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt

TokenType = Literal["access", "refresh"]
_ISSUER = "filevault"


class TokenError(Exception):
    """Raised for any invalid, expired or wrongly typed token."""


@dataclass(frozen=True, slots=True)
class TokenClaims:
    subject: str
    token_type: TokenType
    jti: str
    expires_at: datetime
    family_id: str | None = None


class TokenService:
    def __init__(self, secret: str, algorithm: str, access_ttl: int, refresh_ttl: int) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self.access_ttl = timedelta(seconds=access_ttl)
        self.refresh_ttl = timedelta(seconds=refresh_ttl)

    def _encode(self, claims: TokenClaims) -> str:
        payload: dict[str, object] = {
            "iss": _ISSUER,
            "sub": claims.subject,
            "typ": claims.token_type,
            "jti": claims.jti,
            "iat": datetime.now(UTC),
            "exp": claims.expires_at,
        }
        if claims.family_id:
            payload["fam"] = claims.family_id
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def create_access_token(self, user_id: str) -> tuple[str, TokenClaims]:
        claims = TokenClaims(
            subject=user_id,
            token_type="access",
            jti=str(uuid.uuid4()),
            expires_at=datetime.now(UTC) + self.access_ttl,
        )
        return self._encode(claims), claims

    def create_refresh_token(
        self, user_id: str, family_id: str | None = None
    ) -> tuple[str, TokenClaims]:
        claims = TokenClaims(
            subject=user_id,
            token_type="refresh",
            jti=str(uuid.uuid4()),
            expires_at=datetime.now(UTC) + self.refresh_ttl,
            family_id=family_id or str(uuid.uuid4()),
        )
        return self._encode(claims), claims

    def decode(self, token: str, expected_type: TokenType) -> TokenClaims:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self._algorithm],
                issuer=_ISSUER,
                options={"require": ["exp", "iat", "sub", "jti", "typ", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise TokenError(str(exc)) from exc
        if payload.get("typ") != expected_type:
            raise TokenError("unexpected token type")
        return TokenClaims(
            subject=str(payload["sub"]),
            token_type=expected_type,
            jti=str(payload["jti"]),
            expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
            family_id=payload.get("fam"),
        )


def generate_share_token() -> str:
    return secrets.token_urlsafe(32)


def hash_share_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
