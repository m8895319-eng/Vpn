#!/usr/bin/env python3
"""Differential-test oracle for the WireGate Kotlin crypto core.

Reads one command per line from stdin, writes one result line per command.
Used by the Kotlin harness (android/wgcore tests) — Python's battle-tested
hashlib / hmac / cryptography libraries are the reference implementation.

Commands:
  BLAKE2 <hex-data> <digest-size> <hex-key|->   -> hex digest
  X25519 <hex-scalar> <hex-public>              -> hex shared secret | FAIL
  PUBKEY <hex-scalar>                           -> hex public key
  AEADSEAL <hex-key> <hex-nonce> <hex-aad> <hex-plain> -> hex(ct||tag)
  AEADOPEN <hex-key> <hex-nonce> <hex-aad> <hex-sealed> -> hex-plain | FAIL
  HMAC <hex-key> <hex-msg>                      -> hex digest
  KDF1 <hex-key> <hex-input>                    -> hex t0
  KDF2 <hex-key> <hex-input>                    -> hex t0,t1
  KDF3 <hex-key> <hex-input>                    -> hex t0,t1,t2
"""
import hashlib
import hmac
import sys

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305


def h(s: str) -> bytes:
    return bytes.fromhex(s) if s != "-" else b""


def kdf1(key: bytes, inp: bytes) -> bytes:
    t0 = hmac.new(key, inp, hashlib.blake2s).digest()
    return hmac.new(t0, b"\x01", hashlib.blake2s).digest()


def kdf2(key: bytes, inp: bytes):
    prk = hmac.new(key, inp, hashlib.blake2s).digest()
    t0 = hmac.new(prk, b"\x01", hashlib.blake2s).digest()
    t1 = hmac.new(prk, t0 + b"\x02", hashlib.blake2s).digest()
    return t0, t1


def kdf3(key: bytes, inp: bytes):
    prk = hmac.new(key, inp, hashlib.blake2s).digest()
    t0 = hmac.new(prk, b"\x01", hashlib.blake2s).digest()
    t1 = hmac.new(prk, t0 + b"\x02", hashlib.blake2s).digest()
    t2 = hmac.new(prk, t1 + b"\x03", hashlib.blake2s).digest()
    return t0, t1, t2


def main() -> None:
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        cmd = parts[0]
        result = None
        try:
            if cmd == "BLAKE2":
                data, size, key = h(parts[1]), int(parts[2]), h(parts[3])
                if key:
                    digest = hashlib.blake2s(data, digest_size=size, key=key)
                else:
                    digest = hashlib.blake2s(data, digest_size=size)
                result = digest.hexdigest()
            elif cmd == "X25519":
                scalar, pub = h(parts[1]), h(parts[2])
                priv = X25519PrivateKey.from_private_bytes(scalar)
                peer = X25519PublicKey_from_bytes(pub)
                result = priv.exchange(peer).hex()
            elif cmd == "PUBKEY":
                priv = X25519PrivateKey.from_private_bytes(h(parts[1]))
                result = priv.public_key().public_bytes_raw().hex()
            elif cmd == "AEADSEAL":
                key, nonce, aad, pt = h(parts[1]), h(parts[2]), h(parts[3]), h(parts[4])
                result = ChaCha20Poly1305(key).encrypt(nonce, pt, aad).hex()
            elif cmd == "AEADOPEN":
                key, nonce, aad, sealed = h(parts[1]), h(parts[2]), h(parts[3]), h(parts[4])
                try:
                    result = ChaCha20Poly1305(key).decrypt(nonce, sealed, aad).hex()
                except Exception:
                    result = "FAIL"
            elif cmd == "HMAC":
                result = hmac.new(h(parts[1]), h(parts[2]), hashlib.blake2s).hexdigest()
            elif cmd == "KDF1":
                result = kdf1(h(parts[1]), h(parts[2])).hex()
            elif cmd == "KDF2":
                t0, t1 = kdf2(h(parts[1]), h(parts[2]))
                result = t0.hex() + "," + t1.hex()
            elif cmd == "KDF3":
                t0, t1, t2 = kdf3(h(parts[1]), h(parts[2]))
                result = t0.hex() + "," + t1.hex() + "," + t2.hex()
            else:
                result = "UNKNOWN"
        except Exception as exc:  # noqa: BLE001
            result = "FAIL:" + type(exc).__name__
        sys.stdout.write(result + "\n")
        sys.stdout.flush()


def X25519PublicKey_from_bytes(b: bytes):
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
    return X25519PublicKey.from_public_bytes(b)


if __name__ == "__main__":
    main()
