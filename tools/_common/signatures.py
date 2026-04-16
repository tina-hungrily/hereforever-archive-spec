"""Ed25519 sign / verify + Signature object helpers.

SPEC §7: a Signature object is

    {
      "schema_version": "1.0.0",
      "alg": "ed25519",
      "key_id": "<hex sha256 fingerprint of pubkey>",
      "sig": "<base64 of raw signature bytes>",
      "signed_at": "<RFC 3339>"
    }

Signing payload (SPEC §7.1): RFC 8785 canonical JSON of the enclosing
object with ``signatures`` set to ``[]``. This avoids
signature-on-signature recursion.

v1.0 registers ``alg = "ed25519"`` only. Unknown algs are tolerated (not
errored) by readers — we return ``VerifyResult(kind="skipped")`` so the
caller can log and continue.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from . import canonical

SIGNATURE_SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True)
class KeyPair:
    private: Ed25519PrivateKey
    public: Ed25519PublicKey

    @staticmethod
    def generate() -> "KeyPair":
        sk = Ed25519PrivateKey.generate()
        return KeyPair(private=sk, public=sk.public_key())


@dataclass(frozen=True)
class VerifyResult:
    kind: Literal["ok", "bad", "skipped", "missing_key"]
    alg: str
    key_id: str
    detail: str = ""


def public_key_fingerprint(pub: Ed25519PublicKey) -> str:
    """Hex SHA-256 fingerprint of the raw 32-byte Ed25519 public key."""
    raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return hashlib.sha256(raw).hexdigest()


def public_key_hex(pub: Ed25519PublicKey) -> str:
    raw = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return raw.hex()


def load_public_key_pem(path: str | Path) -> Ed25519PublicKey:
    data = Path(path).read_bytes()
    return _coerce_public(serialization.load_pem_public_key(data))


def load_private_key_pem(path: str | Path, password: bytes | None = None) -> Ed25519PrivateKey:
    data = Path(path).read_bytes()
    return _coerce_private(serialization.load_pem_private_key(data, password=password))


def public_key_to_pem(pub: Ed25519PublicKey) -> bytes:
    return pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def private_key_to_pem(priv: Ed25519PrivateKey, password: bytes | None = None) -> bytes:
    enc = (
        serialization.BestAvailableEncryption(password)
        if password
        else serialization.NoEncryption()
    )
    return priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=enc,
    )


def _coerce_public(obj: object) -> Ed25519PublicKey:
    if not isinstance(obj, Ed25519PublicKey):
        raise ValueError(f"expected Ed25519 public key, got {type(obj).__name__}")
    return obj


def _coerce_private(obj: object) -> Ed25519PrivateKey:
    if not isinstance(obj, Ed25519PrivateKey):
        raise ValueError(f"expected Ed25519 private key, got {type(obj).__name__}")
    return obj


def sign_object(
    obj: dict[str, Any],
    *,
    priv: Ed25519PrivateKey,
    signatures_field: str = "signatures",
    signed_at: datetime | None = None,
) -> dict[str, Any]:
    """Compute the RFC-8785 payload with ``signatures_field=[]``, sign it,
    and return the Signature object ready to append to the array.

    This does NOT mutate ``obj``.
    """
    payload_obj = dict(obj)
    payload_obj[signatures_field] = []
    payload = canonical.canonicalize(payload_obj)
    sig_bytes = priv.sign(payload)
    pub = priv.public_key()
    return {
        "schema_version": SIGNATURE_SCHEMA_VERSION,
        "alg": "ed25519",
        "key_id": public_key_fingerprint(pub),
        "sig": base64.b64encode(sig_bytes).decode("ascii"),
        "signed_at": (signed_at or datetime.now(tz=timezone.utc))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
    }


def verify_signature(
    obj: dict[str, Any],
    signature: dict[str, Any],
    *,
    key_by_fingerprint: dict[str, Ed25519PublicKey],
    signatures_field: str = "signatures",
) -> VerifyResult:
    """Verify a single Signature entry against ``obj``.

    SPEC §7.3: readers MUST verify every registered ``alg`` they know; MAY
    skip unknown ``alg`` (but MUST log). We return a ``VerifyResult`` so
    the caller can aggregate + log.
    """
    alg = signature.get("alg", "")
    key_id = signature.get("key_id", "")

    if alg != "ed25519":
        return VerifyResult(kind="skipped", alg=alg, key_id=key_id,
                            detail=f"unregistered alg: {alg!r}")

    pub = key_by_fingerprint.get(key_id)
    if pub is None:
        return VerifyResult(kind="missing_key", alg=alg, key_id=key_id,
                            detail=f"no key matching fingerprint {key_id}")

    try:
        sig_raw = base64.b64decode(signature["sig"], validate=True)
    except Exception as exc:  # noqa: BLE001 — user input
        return VerifyResult(kind="bad", alg=alg, key_id=key_id,
                            detail=f"base64 decode failed: {exc}")

    payload_obj = dict(obj)
    payload_obj[signatures_field] = []
    payload = canonical.canonicalize(payload_obj)

    try:
        pub.verify(sig_raw, payload)
    except InvalidSignature:
        return VerifyResult(kind="bad", alg=alg, key_id=key_id, detail="invalid signature")

    return VerifyResult(kind="ok", alg=alg, key_id=key_id)
