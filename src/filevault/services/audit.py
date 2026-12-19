"""Audit trail."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from filevault.logging import request_id_var
from filevault.models import AuditEvent


def record(
    session: Session,
    action: str,
    *,
    user_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        user_id=user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        ip_address=ip_address,
        request_id=request_id_var.get(),
        details=details or {},
    )
    session.add(event)
    return event
