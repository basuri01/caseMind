"""Append-only audit log helper."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from models import AuditLog


def log_event(
    db: Session,
    action: str,
    *,
    case_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    details: dict[str, Any] | None = None,
    actor: str = "officer",
    commit: bool = True,
) -> AuditLog:
    entry = AuditLog(
        action=action,
        case_id=case_id,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
        actor=actor,
    )
    db.add(entry)
    if commit:
        db.commit()
    return entry
