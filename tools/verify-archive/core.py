"""verify-archive implementation (SPEC §6 + §7).

Exit codes per tools/verify-archive/README.md:

    0 — archive intact
    1 — other error (I/O, malformed JSON, missing files)
    2 — Merkle root mismatch (non-regenerable leaf differs)
    3 — consent signature verification failed for one or more envelopes
    4 — manifest schema-version unsupported by this verifier

We split CLI wiring from logic so tests can call ``verify()`` directly.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from _common import archive as arch
from _common import merkle, signatures


EXIT_OK = 0
EXIT_GENERIC = 1
EXIT_MERKLE_MISMATCH = 2
EXIT_SIG_FAIL = 3
EXIT_VERSION_UNSUPPORTED = 4


@dataclass
class VerifyReport:
    ok: bool
    exit_code: int
    messages: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def write(self, stream) -> None:
        for w in self.warnings:
            print(f"warning: {w}", file=stream)
        for m in self.messages:
            print(m, file=stream)


def verify(archive_root: Path, *, allow_regenerable_mismatch: bool = False) -> VerifyReport:
    report = VerifyReport(ok=True, exit_code=EXIT_OK)
    paths = arch.ArchivePaths(root=archive_root)

    try:
        if not paths.manifest.exists():
            return _fail(report, EXIT_GENERIC, f"manifest not found: {paths.manifest}")
        manifest = arch.read_manifest(paths)
    except (OSError, json.JSONDecodeError) as exc:
        return _fail(report, EXIT_GENERIC, f"cannot read manifest: {exc}")

    sv = manifest.get("schema_version", "")
    try:
        major = int(sv.split(".", 1)[0])
    except Exception:  # noqa: BLE001
        return _fail(report, EXIT_GENERIC, f"manifest schema_version malformed: {sv!r}")

    if major > arch.SUPPORTED_MAJOR:
        return _fail(
            report,
            EXIT_VERSION_UNSUPPORTED,
            f"manifest schema_version {sv} has MAJOR={major} > supported {arch.SUPPORTED_MAJOR}",
        )

    # ----------------------------- Merkle --------------------------------

    declared_leaves = {leaf["path"]: leaf for leaf in manifest.get("leaves", [])}
    declared_root = manifest.get("merkle_root", "")

    try:
        leaf_paths = arch.relative_paths(paths, arch.iter_leaf_files(paths))
    except OSError as exc:
        return _fail(report, EXIT_GENERIC, f"cannot enumerate leaves: {exc}")

    on_disk_paths = {rel for _, rel in leaf_paths}
    declared_paths = set(declared_leaves.keys())

    missing_on_disk = sorted(declared_paths - on_disk_paths)
    extra_on_disk = sorted(on_disk_paths - declared_paths)
    if missing_on_disk:
        return _fail(
            report,
            EXIT_GENERIC,
            f"manifest references files missing from disk: {missing_on_disk[:5]}",
        )
    if extra_on_disk:
        return _fail(
            report,
            EXIT_GENERIC,
            f"files on disk not declared in manifest: {extra_on_disk[:5]}",
        )

    recomputed: list[merkle.Leaf] = []
    mismatches: list[tuple[str, bool]] = []  # (path, regenerable)
    try:
        for f, rel in leaf_paths:
            entry = declared_leaves[rel]
            actual_digest = merkle.hash_file(str(f))
            declared_digest = bytes.fromhex(entry["sha256"])
            recomputed.append(merkle.Leaf(path=rel, sha256=actual_digest))
            if actual_digest != declared_digest:
                mismatches.append((rel, bool(entry.get("regenerable", False))))
    except (OSError, ValueError) as exc:
        return _fail(report, EXIT_GENERIC, f"hashing failed: {exc}")

    non_regen_mismatch = sorted([p for p, regen in mismatches if not regen])
    regen_mismatch = sorted([p for p, regen in mismatches if regen])

    if non_regen_mismatch:
        return _fail(
            report,
            EXIT_MERKLE_MISMATCH,
            f"non-regenerable leaf hash mismatch: {non_regen_mismatch[:5]}",
        )

    if regen_mismatch and not allow_regenerable_mismatch:
        return _fail(
            report,
            EXIT_MERKLE_MISMATCH,
            f"regenerable leaf hash mismatch: {regen_mismatch[:5]} "
            f"(pass --allow-regenerable-mismatch to treat as a warning)",
        )

    if regen_mismatch:
        report.warnings.append(
            f"{len(regen_mismatch)} regenerable leaf(s) mismatched; continuing per "
            f"--allow-regenerable-mismatch: {regen_mismatch[:5]}"
        )
        # When we tolerate regen mismatches, we still need to compare the
        # declared root; build the tree from *declared* hashes so the root
        # comparison is meaningful.
        tree_leaves = [
            merkle.Leaf(
                path=rel,
                sha256=bytes.fromhex(declared_leaves[rel]["sha256"]),
            )
            for _, rel in leaf_paths
        ]
    else:
        tree_leaves = recomputed

    try:
        result = merkle.build_root(tree_leaves)
    except merkle.EmptyTree as exc:
        return _fail(report, EXIT_GENERIC, f"empty archive: {exc}")

    if result.root.hex() != declared_root:
        return _fail(
            report,
            EXIT_MERKLE_MISMATCH,
            f"merkle root mismatch: computed={result.root.hex()} declared={declared_root}",
        )

    report.messages.append(
        f"merkle: ok (root={declared_root[:16]}…, {len(leaf_paths)} leaves, "
        f"height={result.height})"
    )

    # -------------------------- Consent sigs -----------------------------

    envelopes = arch.load_jsonl(paths.consent_envelopes)
    if not envelopes:
        report.messages.append("consent: ok (no envelopes)")
    else:
        try:
            pub = signatures.load_public_key_pem(paths.consent_pubkey_pem)
        except (OSError, ValueError) as exc:
            return _fail(report, EXIT_GENERIC, f"cannot load consent pubkey: {exc}")
        key_by_fp = {signatures.public_key_fingerprint(pub): pub}

        bad: list[tuple[str, str]] = []
        skipped: list[tuple[str, str]] = []
        total_sigs = 0
        for env in envelopes:
            sigs = env.get("signatures", [])
            if not sigs:
                bad.append((env.get("id", "?"), "no signatures present"))
                continue
            any_ok = False
            for s in sigs:
                total_sigs += 1
                res = signatures.verify_signature(env, s, key_by_fingerprint=key_by_fp)
                if res.kind == "ok":
                    any_ok = True
                elif res.kind == "skipped":
                    skipped.append((env.get("id", "?"), res.detail))
                else:  # bad or missing_key
                    bad.append((env.get("id", "?"), res.detail))
            if not any_ok:
                bad.append((env.get("id", "?"), "no registered alg verified"))

        if bad:
            return _fail(
                report,
                EXIT_SIG_FAIL,
                f"consent signature verification failed for {len(bad)} envelope(s): "
                f"{bad[:3]}",
            )

        for env_id, detail in skipped:
            report.warnings.append(
                f"skipped unregistered alg on envelope {env_id}: {detail}"
            )
        report.messages.append(
            f"consent: ok ({len(envelopes)} envelope(s), "
            f"{total_sigs} signature(s) verified)"
        )

    report.ok = True
    report.exit_code = EXIT_OK
    return report


def _fail(report: VerifyReport, code: int, msg: str) -> VerifyReport:
    report.ok = False
    report.exit_code = code
    report.messages.append(msg)
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="verify-archive",
        description="Verify HereForEver archive integrity (Merkle tree + consent signatures).",
    )
    parser.add_argument("archive_root", type=Path, help="path to subject archive directory")
    parser.add_argument(
        "--allow-regenerable-mismatch",
        action="store_true",
        help="treat regenerable-leaf hash mismatches as warnings (SPEC §6.3).",
    )
    args = parser.parse_args(argv)

    report = verify(
        args.archive_root,
        allow_regenerable_mismatch=args.allow_regenerable_mismatch,
    )
    report.write(sys.stderr if not report.ok else sys.stdout)
    return report.exit_code
