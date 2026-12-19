"""FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from filevault.container import Container
from filevault.errors import AuthenticationError, PermissionDeniedError, RateLimitedError
from filevault.models import User
from filevault.services.auth import AuthService
from filevault.services.files import FileService
from filevault.services.shares import ShareService

bearer = HTTPBearer(auto_error=False, description="Access token from /api/v1/auth/login")


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


def get_session(container: ContainerDep) -> Iterator[Session]:
    with container.db.session() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def client_ip(request: Request) -> str | None:
    """Client address, honouring X-Forwarded-For only from configured trusted proxies."""
    peer = request.client.host if request.client else None
    container: Container = request.app.state.container
    trusted = container.settings.trusted_proxies
    forwarded = request.headers.get("x-forwarded-for")
    if peer and forwarded and ("*" in trusted or peer in trusted):
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        # Walk from the right, skipping trusted hops; first untrusted hop is the client.
        for hop in reversed(hops):
            if hop not in trusted:
                return hop[:45]
        return hops[0][:45] if hops else peer
    return peer


IPDep = Annotated[str | None, Depends(client_ip)]


def auth_rate_limit(request: Request, ip: IPDep) -> None:
    limiter = request.app.state.auth_limiter
    retry = limiter.check(ip or "unknown")
    if retry is not None:
        raise RateLimitedError("too many attempts, slow down", retry_after=retry)


def get_current_user(
    container: ContainerDep,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None:
        raise AuthenticationError("missing bearer token")
    return AuthService(container).authenticate_access_token(session, credentials.credentials)


def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_admin:
        raise PermissionDeniedError("administrator access required")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_admin)]


def get_auth_service(container: ContainerDep) -> AuthService:
    return AuthService(container)


def get_file_service(container: ContainerDep) -> FileService:
    return FileService(container)


def get_share_service(container: ContainerDep) -> ShareService:
    return ShareService(container)


AuthSvc = Annotated[AuthService, Depends(get_auth_service)]
FileSvc = Annotated[FileService, Depends(get_file_service)]
ShareSvc = Annotated[ShareService, Depends(get_share_service)]
