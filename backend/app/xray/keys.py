"""X25519 (REALITY) key handling and per-device VLESS UUIDs.

Key material lives in ``DATA_DIR/xray_reality.json`` (chmod 600), mirroring
how the WireGuard server key is persisted under ``configs/wireguard/``.

Per-device VLESS UUIDs are *derived* from the device's WireGuard private key
(never transmitted on the wire), so no schema change is needed and rotating
keys via "New keys" automatically revokes the old VLESS identity too.
"""
from __future__ import annotations

import base64
import json
import secrets as pysecrets
import threading
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from ..config import settings

_lock = threading.Lock()


def b64url(raw: bytes) -> str:
    """URL-safe base64 without padding — the encoding Xray expects."""
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def generate_reality_keypair() -> tuple[str, str]:
    """Fresh X25519 keypair → (private, public) as url-safe base64."""
    priv = X25519PrivateKey.generate()
    priv_raw = priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub_raw = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return b64url(priv_raw), b64url(pub_raw)


def public_from_private(private_b64: str) -> str:
    """Derive the REALITY public key (pbk) from a stored private key."""
    raw = unb64url(private_b64)
    priv = X25519PrivateKey.from_private_bytes(raw)
    return b64url(priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))


def device_uuid(device_private_key: str) -> str:
    """Stable VLESS client id for a device (uuid5, secret input)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"wiregate:xray:v1:{device_private_key}"))


def new_short_id() -> str:
    """REALITY shortId: 8 hex chars (even length, hex only — xray rules)."""
    return pysecrets.token_hex(4)


def _secrets_file() -> Path:
    return settings.DATA_DIR / "xray_reality.json"


def load_reality_secrets() -> dict:
    """Return {private_key, public_key, short_id}, creating them on first use."""
    with _lock:
        path = _secrets_file()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if {"private_key", "public_key", "short_id"} <= set(data):
                    return data
            except (OSError, ValueError):
                pass  # corrupted → regenerate below
        settings.ensure_dirs()
        private_key, public_key = generate_reality_keypair()
        data = {
            "private_key": private_key,
            "public_key": public_key,
            "short_id": new_short_id(),
        }
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return data
