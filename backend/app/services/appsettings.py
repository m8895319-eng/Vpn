"""Effective application settings: database overrides with env fallback."""
from __future__ import annotations

import secrets
import threading

from ..config import settings
from ..database import SessionLocal
from ..models import Setting

_token_lock = threading.Lock()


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


def set_value(key: str, value: str) -> None:
    """Persist a setting (insert or update)."""
    db = SessionLocal()
    try:
        row = db.get(Setting, key)
        if row:
            row.value = value
        else:
            db.add(Setting(key=key, value=value))
        db.commit()
    finally:
        db.close()


def get_subscription_token() -> str:
    """Secret URL token for the public Happ subscription (generated once)."""
    with _token_lock:
        token = get("happ_subscription_token", "")
        if not token:
            token = secrets.token_urlsafe(24)
            set_value("happ_subscription_token", token)
        return token
