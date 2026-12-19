from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from filevault.api.deps import AdminUser, FileSvc, IPDep, SessionDep
from filevault.errors import NotFoundError, ValidationFailedError
from filevault.models import AuditEvent, ShareLink, User
from filevault.schemas import AdminUserUpdate, AuditEventOut, Page, StatsOut, UserOut
from filevault.services import audit

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=Page[UserOut])
def list_users(
    _: AdminUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[UserOut]:
    total = session.scalar(select(func.count()).select_from(User)) or 0
    rows = session.scalars(select(User).order_by(User.created_at).limit(limit).offset(offset)).all()
    return Page(
        items=[UserOut.model_validate(u) for u in rows], total=total, limit=limit, offset=offset
    )


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str, body: AdminUserUpdate, admin: AdminUser, session: SessionDep, ip: IPDep
) -> UserOut:
    user = session.get(User, user_id)
    if user is None:
        raise NotFoundError("user not found")
    if user.id == admin.id and (body.is_active is False or body.is_admin is False):
        raise ValidationFailedError("administrators cannot demote or disable themselves")
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(user, key, value)
    audit.record(
        session,
        "admin.user_update",
        user_id=admin.id,
        target_type="user",
        target_id=user.id,
        ip_address=ip,
        details=changes,
    )
    return UserOut.model_validate(user)


@router.get("/audit", response_model=Page[AuditEventOut])
def list_audit(
    _: AdminUser,
    session: SessionDep,
    action: str | None = None,
    user_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[AuditEventOut]:
    conditions = []
    if action:
        conditions.append(AuditEvent.action == action)
    if user_id:
        conditions.append(AuditEvent.user_id == user_id)
    total = session.scalar(select(func.count()).select_from(AuditEvent).where(*conditions)) or 0
    rows = session.scalars(
        select(AuditEvent)
        .where(*conditions)
        .order_by(AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return Page(
        items=[AuditEventOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/stats", response_model=StatsOut)
def stats(_: AdminUser, session: SessionDep, files: FileSvc) -> StatsOut:
    base = files.storage_stats(session)
    active = (
        session.scalar(
            select(func.count()).select_from(ShareLink).where(ShareLink.revoked_at.is_(None))
        )
        or 0
    )
    return StatsOut(**base, active_shares=active)
