"""Housekeeping that keeps unbounded tables from growing forever."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import delete
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from filevault.models import AuditEvent, RefreshToken


def prune(session: Session, audit_retention_days: int) -> dict[str, int]:
    """Delete expired refresh tokens and audit events older than the retention window.

    Revoked-but-unexpired refresh tokens are deliberately kept: they are what lets us detect
    replay of a stolen token.
    """
    now = datetime.now(UTC)
    tokens = session.execute(delete(RefreshToken).where(RefreshToken.expires_at < now))
    audit_rows = 0
    if audit_retention_days > 0:
        cutoff = now - timedelta(days=audit_retention_days)
        audit_rows = _rowcount(
            session.execute(delete(AuditEvent).where(AuditEvent.created_at < cutoff))
        )
    return {"refresh_tokens": _rowcount(tokens), "audit_events": audit_rows}


def _rowcount(result: Any) -> int:
    return int(cast("CursorResult[Any]", result).rowcount)
