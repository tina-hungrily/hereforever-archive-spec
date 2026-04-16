from __future__ import annotations

from _common import signatures


def test_sign_then_verify_roundtrip():
    kp = signatures.KeyPair.generate()
    envelope = {"schema_version": "1.0.0", "id": "abc", "signatures": []}
    sig = signatures.sign_object(envelope, priv=kp.private)
    keys = {signatures.public_key_fingerprint(kp.public): kp.public}
    result = signatures.verify_signature(envelope, sig, key_by_fingerprint=keys)
    assert result.kind == "ok"


def test_tampered_payload_fails():
    kp = signatures.KeyPair.generate()
    envelope = {"schema_version": "1.0.0", "id": "abc", "signatures": []}
    sig = signatures.sign_object(envelope, priv=kp.private)
    keys = {signatures.public_key_fingerprint(kp.public): kp.public}
    tampered = dict(envelope)
    tampered["id"] = "abc-tampered"
    result = signatures.verify_signature(tampered, sig, key_by_fingerprint=keys)
    assert result.kind == "bad"


def test_unknown_alg_is_skipped_not_errored():
    kp = signatures.KeyPair.generate()
    envelope = {"schema_version": "1.0.0", "id": "abc", "signatures": []}
    sig = signatures.sign_object(envelope, priv=kp.private)
    sig["alg"] = "pq-hybrid-not-registered-yet"
    keys = {signatures.public_key_fingerprint(kp.public): kp.public}
    result = signatures.verify_signature(envelope, sig, key_by_fingerprint=keys)
    assert result.kind == "skipped"


def test_missing_key_fingerprint():
    kp_sign = signatures.KeyPair.generate()
    kp_other = signatures.KeyPair.generate()
    envelope = {"schema_version": "1.0.0", "id": "abc", "signatures": []}
    sig = signatures.sign_object(envelope, priv=kp_sign.private)
    keys = {signatures.public_key_fingerprint(kp_other.public): kp_other.public}
    result = signatures.verify_signature(envelope, sig, key_by_fingerprint=keys)
    assert result.kind == "missing_key"
