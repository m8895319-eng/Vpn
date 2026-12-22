#!/usr/bin/env python3
"""Sign an APK with APK Signature Scheme v2 (pure Python, no Android SDK).

Algorithm: RSA RSASSA-PKCS1-v1_5 + SHA-256 (signature algorithm ID 0x0103),
content digest: chunked SHA-256 (0xa5/0x5a framing) — the same defaults as
Android's apksigner. ZIP offsets and the chunked digest reuse apksigtool's
tested code; verification is done by `apksigtool verify` (independent pass:
it was confirmed to verify a real AGP/apksigner-signed debug APK).

Input must be an *unsigned* APK (v1/JAR signature may already be present —
add it with jarsigner BEFORE running this tool; the v2 digest covers it).

Usage:
  apk_v2_sign.py --cert cert.der --key privkey.der unsigned.apk signed.apk
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

import apksigtool as ast  # ZIP layout + chunked content digest

V2_BLOCK_ID = 0x7109871A
ALGO_ID = 0x0103  # RSASSA-PKCS1-v1_5 with SHA2-256, CHUNKED_SHA256 content digest
MAGIC = b"APK Sig Block 42"


def lp(data: bytes) -> bytes:
    """uint32 little-endian length-prefixed field."""
    return struct.pack("<I", len(data)) + data


def u32(v: int) -> bytes:
    return struct.pack("<I", v)


def u64(v: int) -> bytes:
    return struct.pack("<Q", v)


def content_digest(path: Path, cd_offset: int) -> bytes:
    """Chunked SHA-256 digest over the APK *without* a signing block.

    On an unsigned file this equals the whole file split into three regions
    (entries / central directory / EOCD) — chunking restarts at each region
    boundary, exactly as verification will recompute it after insertion.
    """
    return ast.apk_digest_chunked(str(path), cd_offset, hashlib.sha256)


def build_v2_block(digest: bytes, cert_der: bytes, spki: bytes, signature: bytes) -> bytes:
    digest_element = u32(ALGO_ID) + u32(len(digest)) + digest
    digests_field = lp(lp(digest_element))
    certs_field = lp(lp(cert_der))
    attrs_field = lp(b"")  # no additional attributes
    signed_data = digests_field + certs_field + attrs_field

    sig_element = u32(ALGO_ID) + u32(len(signature)) + signature
    signatures_field = lp(lp(sig_element))

    signer = lp(signed_data) + signatures_field + lp(spki)
    v2_value = lp(lp(signer))  # u32 total len + sequence of signers

    pair = u64(4 + len(v2_value)) + u32(V2_BLOCK_ID) + v2_value
    size = len(pair) + 8 + len(MAGIC)
    return u64(size) + pair + u64(size) + MAGIC


def signed_data_for(digest: bytes, cert_der: bytes) -> bytes:
    """signed_data field: digests || certificates || (empty) additional attrs."""
    digest_element = u32(ALGO_ID) + u32(len(digest)) + digest
    return lp(lp(digest_element)) + lp(lp(cert_der)) + lp(b"")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cert", required=True, type=Path, help="signer certificate (DER)")
    ap.add_argument("--key", required=True, type=Path, help="private key (PKCS8 DER, no password)")
    ap.add_argument("apk_in", type=Path)
    ap.add_argument("apk_out", type=Path)
    args = ap.parse_args()

    data = args.apk_in.read_bytes()
    if MAGIC in data:
        raise SystemExit("input already contains an APK signing block — sign the unsigned APK")

    cd_offset, eocd_offset, _ = ast.zip_data(str(args.apk_in))
    if data[eocd_offset + 16:eocd_offset + 20] != struct.pack("<I", cd_offset):
        raise SystemExit("EOCD central-directory offset mismatch — malformed zip")

    cert = x509.load_der_x509_certificate(args.cert.read_bytes())
    cert_der = cert.public_bytes(serialization.Encoding.DER)
    key = serialization.load_der_private_key(args.key.read_bytes(), password=None)
    spki = cert.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    digest = content_digest(args.apk_in, cd_offset)
    signed_data = signed_data_for(digest, cert_der)
    signature = key.sign(signed_data, padding.PKCS1v15(), _sha256())
    block = build_v2_block(digest, cert_der, spki, signature)

    new = bytearray(data[:cd_offset]) + block + data[cd_offset:]
    new_eocd = eocd_offset + len(block)
    old_cd = struct.unpack_from("<I", new, new_eocd + 16)[0]
    struct.pack_into("<I", new, new_eocd + 16, old_cd + len(block))

    args.apk_out.write_bytes(bytes(new))
    print(f"signed v2 (algo 0x{ALGO_ID:04x}, RSA-PKCS1v15/SHA-256)")
    print(f"  block: {len(block)} bytes at offset {cd_offset}")
    print(f"  out:   {args.apk_out} ({len(new)} bytes)")


def _sha256():
    from cryptography.hazmat.primitives import hashes
    return hashes.SHA256()


if __name__ == "__main__":
    main()
