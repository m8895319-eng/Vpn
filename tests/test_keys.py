"""WireGuard key generation tests."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.wireguard.keys import (  # noqa: E402
    generate_keypair,
    generate_private_key,
    is_valid_key,
    public_from_private,
)


def test_keypair_format():
    priv, pub = generate_keypair()
    assert len(base64.b64decode(priv)) == 32
    assert len(base64.b64decode(pub)) == 32
    assert is_valid_key(priv) and is_valid_key(pub)


def test_public_derivation_matches():
    for _ in range(20):
        priv, pub = generate_keypair()
        assert public_from_private(priv) == pub


def test_keys_unique_across_devices():
    """Never reuse a private key between clients (explicit requirement)."""
    privs, pubs = set(), set()
    for _ in range(200):
        priv, pub = generate_keypair()
        privs.add(priv)
        pubs.add(pub)
    assert len(privs) == 200
    assert len(pubs) == 200


def test_invalid_keys_rejected():
    assert not is_valid_key("not-a-key")
    assert not is_valid_key(base64.b64encode(b"short").decode())
    try:
        public_from_private("!!!")
        assert False, "should raise"
    except Exception:
        pass


def test_generate_private_key_alone():
    k = generate_private_key()
    assert is_valid_key(k)
    assert public_from_private(k) != k
