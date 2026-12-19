from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from filevault.api.deps import CurrentUser, FileSvc, IPDep, SessionDep, ShareSvc
from filevault.api.streaming import attachment, read_chunks
from filevault.errors import PayloadTooLargeError
from filevault.schemas import (
    FileOut,
    FileUpdate,
    FileVersionOut,
    FolderListing,
    Page,
    ShareCreate,
    ShareCreated,
    ShareOut,
)

router = APIRouter(prefix="/files", tags=["files"])


def _check_length(request: Request, limit: int) -> None:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit + 1024 * 1024:
        raise PayloadTooLargeError(f"upload exceeds the maximum of {limit} bytes")


@router.post("", response_model=FileOut, status_code=status.HTTP_201_CREATED)
def upload_file(
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    svc: FileSvc,
    ip: IPDep,
    upload: Annotated[UploadFile, File(alias="file")],
    folder: Annotated[str, Form()] = "/",
    name: Annotated[str | None, Form()] = None,
) -> FileOut:
    """Upload a new file (multipart/form-data). Content is encrypted before storage."""
    _check_length(request, svc.c.settings.max_upload_bytes)
    file = svc.upload(
        session,
        user,
        name=name or upload.filename or "unnamed",
        folder=folder,
        content_type=upload.content_type or "application/octet-stream",
        stream=read_chunks(upload.file),
        ip=ip,
    )
    return FileOut.model_validate(file)


@router.get("", response_model=Page[FileOut])
def list_files(
    user: CurrentUser,
    session: SessionDep,
    svc: FileSvc,
    folder: str | None = None,
    q: Annotated[str | None, Query(max_length=255, description="Name contains")] = None,
    trashed: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[FileOut]:
    items, total = svc.list_files(
        session, user, folder=folder, query=q, trashed=trashed, limit=limit, offset=offset
    )
    return Page(
        items=[FileOut.model_validate(i) for i in items], total=total, limit=limit, offset=offset
    )


@router.get("/folders", response_model=FolderListing)
def list_folders(
    user: CurrentUser, session: SessionDep, svc: FileSvc, folder: str = "/"
) -> FolderListing:
    return FolderListing(folder=folder, subfolders=svc.subfolders(session, user, folder))


@router.get("/{file_id}", response_model=FileOut)
def get_file(file_id: str, user: CurrentUser, session: SessionDep, svc: FileSvc) -> FileOut:
    return FileOut.model_validate(svc.get(session, user, file_id, include_deleted=True))


@router.patch("/{file_id}", response_model=FileOut)
def update_file(
    file_id: str, body: FileUpdate, user: CurrentUser, session: SessionDep, svc: FileSvc, ip: IPDep
) -> FileOut:
    file = svc.get(session, user, file_id)
    return FileOut.model_validate(
        svc.update(session, user, file, name=body.name, folder=body.folder, ip=ip)
    )


@router.get("/{file_id}/content", response_class=StreamingResponse)
def download_file(
    file_id: str,
    user: CurrentUser,
    session: SessionDep,
    svc: FileSvc,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> StreamingResponse:
    """Download decrypted content; integrity is verified while streaming."""
    file = svc.get(session, user, file_id)
    chosen = svc.version_of(file, version)
    return attachment(
        svc.open_version(chosen), file.name, file.content_type, chosen.size, chosen.sha256
    )


@router.put("/{file_id}/content", response_model=FileOut)
def upload_version(
    file_id: str,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    svc: FileSvc,
    ip: IPDep,
    upload: Annotated[UploadFile, File(alias="file")],
) -> FileOut:
    """Upload a new version of an existing file."""
    _check_length(request, svc.c.settings.max_upload_bytes)
    file = svc.get(session, user, file_id)
    svc.upload(
        session,
        user,
        name=file.name,
        folder=file.folder,
        content_type=upload.content_type or file.content_type,
        stream=read_chunks(upload.file),
        file=file,
        ip=ip,
    )
    return FileOut.model_validate(file)


@router.get("/{file_id}/versions", response_model=list[FileVersionOut])
def list_versions(
    file_id: str, user: CurrentUser, session: SessionDep, svc: FileSvc
) -> list[FileVersionOut]:
    file = svc.get(session, user, file_id)
    return [FileVersionOut.model_validate(v) for v in file.versions]


@router.post("/{file_id}/trash", status_code=status.HTTP_204_NO_CONTENT)
def trash_file(
    file_id: str, user: CurrentUser, session: SessionDep, svc: FileSvc, ip: IPDep
) -> Response:
    svc.trash(session, user, svc.get(session, user, file_id), ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{file_id}/restore", response_model=FileOut)
def restore_file(
    file_id: str, user: CurrentUser, session: SessionDep, svc: FileSvc, ip: IPDep
) -> FileOut:
    file = svc.get(session, user, file_id, include_deleted=True)
    svc.restore(session, user, file, ip)
    return FileOut.model_validate(file)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def purge_file(
    file_id: str, user: CurrentUser, session: SessionDep, svc: FileSvc, ip: IPDep
) -> Response:
    """Permanently delete a file and every version of it."""
    svc.purge(session, user, svc.get(session, user, file_id, include_deleted=True), ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ shares
@router.post("/{file_id}/shares", response_model=ShareCreated, status_code=status.HTTP_201_CREATED)
def create_share(
    file_id: str,
    body: ShareCreate,
    user: CurrentUser,
    session: SessionDep,
    svc: FileSvc,
    shares: ShareSvc,
    ip: IPDep,
) -> ShareCreated:
    """Create a public link. The token is shown once and cannot be recovered."""
    file = svc.get(session, user, file_id)
    share, token = shares.create(
        session,
        user,
        file,
        expires_in_seconds=body.expires_in_seconds,
        max_downloads=body.max_downloads,
        password=body.password,
        ip=ip,
    )
    base = shares.c.settings.public_base_url
    return ShareCreated(
        **ShareOut.model_validate(share).model_dump(), token=token, url=f"{base}/s/{token}"
    )


@router.get("/{file_id}/shares", response_model=list[ShareOut])
def list_shares(
    file_id: str, user: CurrentUser, session: SessionDep, svc: FileSvc, shares: ShareSvc
) -> list[ShareOut]:
    file = svc.get(session, user, file_id)
    return [ShareOut.model_validate(s) for s in shares.list_for_file(session, user, file)]
