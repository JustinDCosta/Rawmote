"""Signing an app for Android, which installs nothing without a signature.

https://source.android.com/docs/security/features/apksigning/v2
"""

from __future__ import annotations

import hashlib
import struct

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

RSA_SHA256 = struct.pack("<I", 0x0103)
SCHEME_V2 = 0x7109871A
CHUNK = 1024 * 1024
LIST_OFFSET = 16  # where the last record of a zip file says at which byte its list of files begins


def sign(apk: bytes, key: rsa.RSAPrivateKey, certificate: x509.Certificate) -> bytes:
    """Put a signature in front of the list of files, where nothing that reads zip files minds it."""
    end = apk.rindex(b"PK\x05\x06")
    (listing,) = struct.unpack_from("<I", apk, end + LIST_OFFSET)
    digest = _digest(apk[:listing], apk[listing:end], apk[end:])

    signed = _packed(_packed(RSA_SHA256 + _packed(digest)), _packed(certificate.public_bytes(serialization.Encoding.DER)), b"")
    signature = key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    public = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    signer = _packed(signed, _packed(RSA_SHA256 + _packed(signature)), public)

    signers = _packed(_packed(signer))
    pair = struct.pack("<QI", 4 + len(signers), SCHEME_V2) + signers
    size = struct.pack("<Q", len(pair) + 24)
    block = size + pair + size + b"APK Sig Block 42"
    moved = bytearray(apk[end:])
    struct.pack_into("<I", moved, LIST_OFFSET, listing + len(block))
    return apk[:listing] + block + apk[listing:end] + moved


def _packed(*parts: bytes) -> bytes:
    """Each part with its length in front."""
    return b"".join(struct.pack("<I", len(part)) + part for part in parts)


def _digest(*sections: bytes) -> bytes:
    chunks = [section[at : at + CHUNK] for section in sections for at in range(0, len(section), CHUNK)]
    digests = [hashlib.sha256(b"\xa5" + struct.pack("<I", len(chunk)) + chunk).digest() for chunk in chunks]
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunks)) + b"".join(digests)).digest()
