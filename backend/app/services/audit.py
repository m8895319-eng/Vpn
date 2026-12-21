"""Audit trail helpers."""
from __future__ import annotations

from ..database import SessionLocal
from ..models import AuditLog


def audit(action: str, *, actor: str = "system", target: str | None = None,
          details: str | None = None) -> None:
    db = SessionLocal()
    try:
        db.add(AuditLog(actor=actor, action=action, target=target, details=details))
        db.commit()
    except Exception:  # never break the main flow because of logging
        db.rollback()
    finally:
        db.close()
