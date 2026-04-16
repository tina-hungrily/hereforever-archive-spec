from __future__ import annotations

import json

import pytest

from _common import archive as arch
from _common import signatures


def test_clean_archive_verifies(synthetic_archive, verify_archive_core):
    report = verify_archive_core.verify(synthetic_archive.root)
    assert report.ok is True
    assert report.exit_code == 0


def test_non_regenerable_mismatch_rejected(synthetic_archive, verify_archive_core):
    # Tamper with transcripts/responses.jsonl — non-regenerable.
    path = synthetic_archive.root / "transcripts" / "responses.jsonl"
    path.write_bytes(path.read_bytes() + b"\n# injected garbage\n")
    report = verify_archive_core.verify(synthetic_archive.root)
    assert report.exit_code == verify_archive_core.EXIT_MERKLE_MISMATCH


def test_regenerable_mismatch_rejected_without_flag(synthetic_archive, verify_archive_core):
    # Tamper with a regenerable leaf (embeddings).
    emb_dir = synthetic_archive.root / "embeddings"
    [emb_file] = list(emb_dir.glob("*.jsonl"))
    emb_file.write_bytes(emb_file.read_bytes() + b"\n")
    report = verify_archive_core.verify(synthetic_archive.root)
    assert report.exit_code == verify_archive_core.EXIT_MERKLE_MISMATCH


def test_regenerable_mismatch_tolerated_with_flag(synthetic_archive, verify_archive_core):
    emb_dir = synthetic_archive.root / "embeddings"
    [emb_file] = list(emb_dir.glob("*.jsonl"))
    emb_file.write_bytes(emb_file.read_bytes() + b"\n")
    report = verify_archive_core.verify(
        synthetic_archive.root, allow_regenerable_mismatch=True,
    )
    assert report.ok is True
    assert report.exit_code == 0
    assert any("regenerable" in w for w in report.warnings)


def test_forged_consent_signature_rejected(synthetic_archive, verify_archive_core):
    # Overwrite consent pubkey with an unrelated key so existing sigs fail.
    rogue = signatures.KeyPair.generate()
    (synthetic_archive.root / "keys" / "consent-pubkey.pem").write_bytes(
        signatures.public_key_to_pem(rogue.public)
    )
    # Also update manifest.consent_pubkey + manifest.leaves for the pem
    # file hash so we pass Merkle and get to the sig check.
    paths = arch.ArchivePaths(root=synthetic_archive.root)
    manifest = arch.read_manifest(paths)
    manifest["consent_pubkey"] = signatures.public_key_hex(rogue.public)

    # Recompute just the leaf + merkle root for the key-pem change.
    from _common import merkle as _merkle
    new_leaves = []
    merkle_leaves = []
    for lf in manifest["leaves"]:
        p = synthetic_archive.root / lf["path"]
        digest = _merkle.hash_file(str(p))
        new_leaves.append({"path": lf["path"], "sha256": digest.hex(),
                            "regenerable": lf["regenerable"]})
        merkle_leaves.append(_merkle.Leaf(path=lf["path"], sha256=digest))
    root = _merkle.build_root(merkle_leaves)
    manifest["leaves"] = new_leaves
    manifest["merkle_root"] = root.root.hex()
    manifest["merkle_height"] = root.height
    arch.write_manifest(paths, manifest)

    report = verify_archive_core.verify(synthetic_archive.root)
    assert report.exit_code == verify_archive_core.EXIT_SIG_FAIL


def test_unsupported_major_version_rejected(synthetic_archive, verify_archive_core):
    paths = arch.ArchivePaths(root=synthetic_archive.root)
    manifest = arch.read_manifest(paths)
    manifest["schema_version"] = "2.0.0"
    arch.write_manifest(paths, manifest)
    report = verify_archive_core.verify(synthetic_archive.root)
    assert report.exit_code == verify_archive_core.EXIT_VERSION_UNSUPPORTED


def test_missing_manifest_is_generic_error(tmp_path, verify_archive_core):
    report = verify_archive_core.verify(tmp_path)
    assert report.exit_code == verify_archive_core.EXIT_GENERIC


def test_extra_file_on_disk_is_generic_error(synthetic_archive, verify_archive_core):
    (synthetic_archive.root / "oops.txt").write_text("hi")
    report = verify_archive_core.verify(synthetic_archive.root)
    assert report.exit_code == verify_archive_core.EXIT_GENERIC
    assert any("not declared in manifest" in m for m in report.messages)


def test_cli_main_exits_zero_on_clean_archive(synthetic_archive, verify_archive_core):
    code = verify_archive_core.main([str(synthetic_archive.root)])
    assert code == 0
