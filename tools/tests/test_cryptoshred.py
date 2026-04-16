from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from _common import archive as arch
from _common import signatures as _sigs


def _consent_pubkey_fingerprint_from_manifest(archive_root: Path) -> str:
    paths = arch.ArchivePaths(root=archive_root)
    manifest = arch.read_manifest(paths)
    return hashlib.sha256(bytes.fromhex(manifest["consent_pubkey"])).hexdigest()


def test_dry_run_computes_entry_but_writes_nothing(
    synthetic_archive, cryptoshred_core, attestation_keypair_pem,
    verify_archive_core,
):
    priv_pem, _pub_pem, _fp = attestation_keypair_pem
    log_before = (synthetic_archive.root / "cryptoshred-log.jsonl").read_bytes()

    report = cryptoshred_core.run_shred(
        synthetic_archive.root,
        trigger="family_revocation",
        dry_run=True,
        signing_key_pem=priv_pem,
    )
    assert report.ok is True
    assert report.exit_code == 0
    assert report.entry is not None
    # Phase 1 invariant: extensions["phase"] == "1-audit-only".
    assert report.entry["extensions"]["phase"] == "1-audit-only"

    log_after = (synthetic_archive.root / "cryptoshred-log.jsonl").read_bytes()
    assert log_before == log_after

    # Archive still verifies (we did not mutate the manifest either).
    vr = verify_archive_core.verify(synthetic_archive.root)
    assert vr.ok is True


def test_non_dry_run_flips_status_and_appends(
    synthetic_archive, cryptoshred_core, attestation_keypair_pem,
    verify_archive_core,
):
    priv_pem, _pub_pem, _fp = attestation_keypair_pem

    report = cryptoshred_core.run_shred(
        synthetic_archive.root,
        trigger="family_revocation",
        dry_run=False,
        signing_key_pem=priv_pem,
    )
    assert report.ok is True

    paths = arch.ArchivePaths(root=synthetic_archive.root)
    manifest = arch.read_manifest(paths)
    assert manifest["cryptoshred_status"] == "shredded"

    # Log has exactly one entry.
    entries = arch.load_jsonl(synthetic_archive.root / "cryptoshred-log.jsonl")
    assert len(entries) == 1

    # Manifest is re-rooted — verify-archive still passes.
    vr = verify_archive_core.verify(synthetic_archive.root)
    assert vr.ok is True, f"messages: {vr.messages}"


def test_verify_detects_tampered_signature(
    synthetic_archive, cryptoshred_core, attestation_keypair_pem,
):
    priv_pem, pub_pem, _ = attestation_keypair_pem
    cryptoshred_core.run_shred(
        synthetic_archive.root,
        trigger="family_revocation",
        dry_run=False,
        signing_key_pem=priv_pem,
    )

    log_path = synthetic_archive.root / "cryptoshred-log.jsonl"
    rows = [json.loads(line) for line in log_path.read_text().splitlines() if line]
    # Corrupt the signature bytes.
    rows[0]["signatures"][0]["sig"] = "AAAA" + rows[0]["signatures"][0]["sig"][4:]
    log_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    fp = _consent_pubkey_fingerprint_from_manifest(synthetic_archive.root)

    report = cryptoshred_core.verify_shred(
        synthetic_archive.root,
        pubkey_fingerprint=fp,
        attestation_pubkey_pem=pub_pem,
    )
    assert report.exit_code == cryptoshred_core.EXIT_SIG_FAIL


def test_verify_detects_missing_fingerprint(
    synthetic_archive, cryptoshred_core, attestation_keypair_pem,
):
    priv_pem, pub_pem, _ = attestation_keypair_pem
    cryptoshred_core.run_shred(
        synthetic_archive.root,
        trigger="family_revocation",
        dry_run=False,
        signing_key_pem=priv_pem,
    )

    report = cryptoshred_core.verify_shred(
        synthetic_archive.root,
        pubkey_fingerprint="0" * 64,
        attestation_pubkey_pem=pub_pem,
    )
    assert report.exit_code == cryptoshred_core.EXIT_FINGERPRINT_MISSING


def test_verify_detects_missing_region(
    synthetic_archive, cryptoshred_core, attestation_keypair_pem,
):
    priv_pem, pub_pem, _ = attestation_keypair_pem
    cryptoshred_core.run_shred(
        synthetic_archive.root,
        trigger="family_revocation",
        dry_run=False,
        signing_key_pem=priv_pem,
        regions=["us-east-1"],  # incomplete set
    )
    fp = _consent_pubkey_fingerprint_from_manifest(synthetic_archive.root)

    report = cryptoshred_core.verify_shred(
        synthetic_archive.root,
        pubkey_fingerprint=fp,
        attestation_pubkey_pem=pub_pem,
        required_regions=["us-east-1", "us-west-2", "eu-central-1"],
    )
    assert report.exit_code == cryptoshred_core.EXIT_REGIONS_MISSING


def test_verify_happy_path(
    synthetic_archive, cryptoshred_core, attestation_keypair_pem,
):
    priv_pem, pub_pem, _ = attestation_keypair_pem
    cryptoshred_core.run_shred(
        synthetic_archive.root,
        trigger="family_revocation",
        dry_run=False,
        signing_key_pem=priv_pem,
    )
    fp = _consent_pubkey_fingerprint_from_manifest(synthetic_archive.root)
    report = cryptoshred_core.verify_shred(
        synthetic_archive.root,
        pubkey_fingerprint=fp,
        attestation_pubkey_pem=pub_pem,
    )
    assert report.ok is True
    assert report.exit_code == 0
    assert report.entries_matched == 1


def test_verify_empty_log(synthetic_archive, cryptoshred_core, attestation_keypair_pem):
    _priv, pub_pem, _fp = attestation_keypair_pem
    # Untouched archive has an empty cryptoshred-log.jsonl.
    report = cryptoshred_core.verify_shred(
        synthetic_archive.root,
        pubkey_fingerprint="0" * 64,
        attestation_pubkey_pem=pub_pem,
    )
    assert report.exit_code == cryptoshred_core.EXIT_ENTRY_MISSING
