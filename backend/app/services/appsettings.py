"""Effective application settings: database overrides with env fallback."""
from __future__ import annotations

from ..config import settings
from ..database import SessionLocal
from ..models import Setting


def get(key: str, default: str = "") -> str:
    db = SessionLocal()
    try:
        row = db.get(Setting, key)
        if row is not None and row.value != "":
            return row.value
        return default
    finally:
        db.close()


def get_int(key: str, default: int) -> int:
    try:
        return int(get(key, str(default)))
    except ValueError:
        return default


def get_dns() -> str:
    return get("wg_dns", settings.WG_DNS)


def get_mtu() -> int:
    return get_int("wg_mtu", settings.WG_MTU)


def get_keepalive() -> int:
    return get_int("device_keepalive", 25)
