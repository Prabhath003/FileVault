from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status
from fastapi.responses import StreamingResponse

from filevault.api.deps import CurrentUser, FileSvc, IPDep, SessionDep, ShareSvc, auth_rate_limit
from filevault.api.streaming import attachment
from filevault.schemas import PublicShareOut

router = APIRouter(tags=["shares"])


@router.delete("/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_share(
    share_id: str, user: CurrentUser, session: SessionDep, shares: ShareSvc, ip: IPDep
) -> Response:
    shares.revoke(session, user, share_id, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/public/{token}", response_model=PublicShareOut)
def public_info(token: str, session: SessionDep, shares: ShareSvc) -> PublicShareOut:
    """Metadata for a share link (no download is counted)."""
    share = shares.resolve(session, token)
    version = share.file.current_version
    return PublicShareOut(
        name=share.file.name,
        size=version.size,
        content_type=share.file.content_type,
        sha256=version.sha256,
        expires_at=share.expires_at,
        requires_password=share.has_password,
    )


@router.get(
    "/public/{token}/content",
    response_class=StreamingResponse,
    dependencies=[Depends(auth_rate_limit)],
)
def public_download(
    token: str,
    session: SessionDep,
    shares: ShareSvc,
    files: FileSvc,
    ip: IPDep,
    x_share_password: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """Download via share link. Supply the password in the ``X-Share-Password`` header."""
    share = shares.resolve(session, token)
    shares.check_password(share, x_share_password)
    shares.consume(session, share, ip)
    version = share.file.current_version
    # Commit the counter before streaming so a slow client cannot bypass limits.
    session.commit()
    return attachment(
        files.open_version(version),
        share.file.name,
        share.file.content_type,
        version.size,
        version.sha256,
    )
