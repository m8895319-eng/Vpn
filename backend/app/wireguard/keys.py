"""WireGuard key generation (X25519, Curve25519 — WireGuard's standard)."""
from __future__ import annotations

import base64

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _unb64(value: str) -> bytes:
    raw = base64.b64decode(value.encode("ascii"), validate=True)
    if len(raw) != 32:
        raise ValueError("WireGuard keys must decode to exactly 32 bytes")
    return raw


def generate_private_key() -> str:
    """Generate a new X25519 private key, base64-encoded (WireGuard format)."""
    priv = X25519PrivateKey.generate()
    return _b64(priv.private_bytes_raw())


def public_from_private(private_key: str) -> str:
    """Derive the base64 public key from a base64 private key."""
    raw = _unb64(private_key)
    priv = X25519PrivateKey.from_private_bytes(raw)
    return _b64(priv.public_key().public_bytes_raw())


def generate_keypair() -> tuple[str, str]:
    """Return (private_key, public_key) — never reused across devices."""
    priv = generate_private_key()
    return priv, public_from_private(priv)


def is_valid_key(value: str) -> bool:
    try:
        _unb64(value)
        return True
    except Exception:
        return False
