"""cryptoshred run + verify (SPEC §9).

Phase 1 notes (documented in the extended tool README too):

- ``run`` in Phase 1 is **audit-log-only**. It builds + signs the
  cryptoshred-audit entry per SPEC §5.5, appends to
  ``cryptoshred-log.jsonl``, and flips ``manifest.cryptoshred_status``.
  It does **not** call into a real HSM or destroy real KEK material —
  that is Phase 2 work.
- ``run --dry-run`` performs every computation but writes nothing; the
  audit entry is printed to stdout so the cryptoshred-dry-run eval can
  assert on it.
- The attestation-signing key is loaded from
  ``$HEREFOREVER_ATTESTATION_PRIVATE_KEY`` (path to a PEM) or, failing
  that, ``--signing-key <pem>``.
- ``verify`` reads the attestation pubkey from ``--attestation-pubkey
  <pem>`` or, failing that, ``governance/attestation-key.pem`` relative
  to the archive-spec repo.

Exit codes:

    0 — verify: all audit entries sign ok, subject's pre-shred key is
        present, every required region is accounted for;
        run:   dry-run or non-dry completed ok.
    1 — generic error (I/O, JSON malformed, missing inputs).
    2 — signature verification failed for one or more audit entries.
    3 — required regions missing from the audit log.
    4 — subject's pre-shred key fingerprint absent from every entry.
    5 — no matching audit entry at all.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from _common import archive as arch
from _common import merkle, signatures


EXIT_OK = 0
EXIT_GENERIC = 1
EXIT_SIG_FAIL = 2
EXIT_REGIONS_MISSING = 3
EXIT_FINGERPRINT_MISSING = 4
EXIT_ENTRY_MISSING = 5

DEFAULT_REGIONS = ["us-east-1", "us-west-2", "eu-central-1"]

AUDIT_SCHEMA_VERSION = "1.0.0"


# -----------------------------------------------------------------------------
# Run (append a new shred event).
# -----------------------------------------------------------------------------


@dataclass
class RunReport:
    ok: bool
    exit_code: int
    entry: dict | None = None
    messages: list[str] = field(default_factory=list)

    def write(self, stream) -> None:
        for m in self.messages:
            print(m, file=stream)
        if self.entry is not None:
            print(json.dumps(self.entry, indent=2, sort_keys=True), file=stream)


def run_shred(
    archive_root: Path,
    *,
    trigger: str,
    dry_run: bool,
    signing_key_pem: Path,
    regions: list[str] | None = None,
    now: datetime | None = None,
) -> RunReport:
    report = RunReport(ok=True, exit_code=EXIT_OK)
    paths = arch.ArchivePaths(root=archive_root)

    if trigger not in {"family_revocation", "legal_order", "subject_authorized_in_life"}:
        return _fail_run(report, EXIT_GENERIC, f"unknown trigger: {trigger!r}")

    try:
        manifest = arch.read_manifest(paths)
    except (OSError, json.JSONDecodeError) as exc:
        return _fail_run(report, EXIT_GENERIC, f"cannot read manifest: {exc}")

    subject_id = manifest.get("subject_id", "")
    if not subject_id:
        return _fail_run(report, EXIT_GENERIC, "manifest missing subject_id")
    consent_pubkey_hex = manifest.get("consent_pubkey", "")
    if not consent_pubkey_hex:
        return _fail_run(report, EXIT_GENERIC, "manifest missing consent_pubkey")

    # In Phase 1, the KEK fingerprint set includes the subject's consent
    # pubkey fingerprint as a durable cross-reference. Phase 2 will add
    # real KEK fingerprints returned by the HSM destruction op.
    import hashlib
    try:
        consent_key_raw = bytes.fromhex(consent_pubkey_hex)
    except ValueError:
        return _fail_run(report, EXIT_GENERIC, "manifest.consent_pubkey not hex")
    consent_fp = hashlib.sha256(consent_key_raw).hexdigest()

    ts = (now or datetime.now(tz=timezone.utc)).isoformat(timespec="seconds").replace("+00:00", "Z")

    entry: dict = {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "event_id": str(uuid.uuid4()),
        "subject_pseudonymous_id": subject_id,
        "trigger_path": trigger,
        "regions": list(regions or DEFAULT_REGIONS),
        "key_fingerprints": [consent_fp],
        "requested_at": ts,
        "completed_at": ts,
        "signatures": [],
        "extensions": {"phase": "1-audit-only"},
    }

    # Load the attestation signing key and sign.
    try:
        priv = signatures.load_private_key_pem(signing_key_pem)
    except (OSError, ValueError) as exc:
        return _fail_run(report, EXIT_GENERIC, f"cannot load signing key: {exc}")

    signature = signatures.sign_object(entry, priv=priv)
    entry["signatures"] = [signature]

    report.entry = entry

    if dry_run:
        report.messages.append(
            "cryptoshred: DRY-RUN — computed audit entry below; archive unchanged."
        )
        return report

    # Non-dry: append to log, flip status, rebuild manifest.
    try:
        arch.append_jsonl(paths.cryptoshred_log, entry)
    except OSError as exc:
        return _fail_run(report, EXIT_GENERIC, f"cannot append audit log: {exc}")

    manifest["cryptoshred_status"] = "shredded"

    # Recompute Merkle tree + rewrite manifest.
    try:
        leaf_paths = arch.relative_paths(paths, arch.iter_leaf_files(paths))
        new_leaves: list[dict] = []
        merkle_leaves: list[merkle.Leaf] = []
        declared = {lf["path"]: lf for lf in manifest.get("leaves", [])}
        for f, rel in sorted(leaf_paths, key=lambda t: t[1]):
            digest = merkle.hash_file(str(f))
            regenerable = bool(declared.get(rel, {}).get("regenerable", False))
            # cryptoshred-log.jsonl is non-regenerable — committed audit trail.
            if rel == "cryptoshred-log.jsonl":
                regenerable = False
            new_leaves.append(
                {"path": rel, "sha256": digest.hex(), "regenerable": regenerable}
            )
            merkle_leaves.append(merkle.Leaf(path=rel, sha256=digest))
        result = merkle.build_root(merkle_leaves)
        manifest["leaves"] = new_leaves
        manifest["merkle_root"] = result.root.hex()
        manifest["merkle_height"] = result.height
        arch.write_manifest(paths, manifest)
    except (OSError, ValueError, merkle.EmptyTree) as exc:
        return _fail_run(report, EXIT_GENERIC, f"manifest rebuild failed: {exc}")

    report.messages.append(
        f"cryptoshred: ok — {trigger} appended; manifest re-rooted; "
        f"status=shredded. NOTE: Phase 1 is audit-log-only; real KEK "
        f"destruction is Phase 2 HSM integration."
    )
    return report


def _fail_run(report: RunReport, code: int, msg: str) -> RunReport:
    report.ok = False
    report.exit_code = code
    report.messages.append(msg)
    return report


# -----------------------------------------------------------------------------
# Verify (family-runnable).
# -----------------------------------------------------------------------------


@dataclass
class VerifyReport:
    ok: bool
    exit_code: int
    entries_matched: int = 0
    messages: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def write(self, stream) -> None:
        for w in self.warnings:
            print(f"warning: {w}", file=stream)
        for m in self.messages:
            print(m, file=stream)


def verify_shred(
    archive_root: Path,
    *,
    pubkey_fingerprint: str,
    attestation_pubkey_pem: Path,
    required_regions: list[str] | None = None,
) -> VerifyReport:
    report = VerifyReport(ok=True, exit_code=EXIT_OK)
    paths = arch.ArchivePaths(root=archive_root)

    try:
        pub = signatures.load_public_key_pem(attestation_pubkey_pem)
    except (OSError, ValueError) as exc:
        return _fail_verify(report, EXIT_GENERIC, f"cannot load attestation pubkey: {exc}")
    attest_fp = signatures.public_key_fingerprint(pub)

    try:
        entries = arch.load_jsonl(paths.cryptoshred_log)
    except ValueError as exc:
        return _fail_verify(report, EXIT_GENERIC, f"cannot read cryptoshred log: {exc}")

    if not entries:
        return _fail_verify(report, EXIT_ENTRY_MISSING, "cryptoshred-log.jsonl is empty")

    key_by_fp = {attest_fp: pub}
    matched = 0
    regions_seen: set[str] = set()
    fingerprint_found = False
    bad: list[str] = []

    for i, entry in enumerate(entries):
        body = {k: v for k, v in entry.items() if k != "signatures"}
        body["signatures"] = []
        sigs = entry.get("signatures", [])
        if not sigs:
            bad.append(f"entry {i} has no signatures")
            continue
        any_ok = False
        for s in sigs:
            res = signatures.verify_signature(entry, s, key_by_fingerprint=key_by_fp)
            if res.kind == "ok":
                any_ok = True
            elif res.kind == "skipped":
                report.warnings.append(f"entry {i} skipped unregistered alg: {res.detail}")
            elif res.kind == "missing_key":
                report.warnings.append(
                    f"entry {i} signed by unknown attestation fingerprint {res.key_id}"
                )
            else:
                bad.append(f"entry {i} signature {res.detail}")
        if not any_ok:
            bad.append(f"entry {i} had no registered-alg signature verify")
            continue

        # This entry is well-signed. Aggregate.
        matched += 1
        for r in entry.get("regions", []):
            regions_seen.add(r)
        if pubkey_fingerprint in entry.get("key_fingerprints", []):
            fingerprint_found = True

    if bad:
        return _fail_verify(
            report,
            EXIT_SIG_FAIL,
            f"cryptoshred verify — {len(bad)} signature failure(s): {bad[:3]}",
        )

    report.entries_matched = matched

    if not fingerprint_found:
        return _fail_verify(
            report,
            EXIT_FINGERPRINT_MISSING,
            f"pre-shred key fingerprint {pubkey_fingerprint} not present in any audit entry",
        )

    req = set(required_regions or DEFAULT_REGIONS)
    missing_regions = sorted(req - regions_seen)
    if missing_regions:
        return _fail_verify(
            report,
            EXIT_REGIONS_MISSING,
            f"audit log missing region(s): {missing_regions}",
        )

    report.messages.append(
        f"cryptoshred: verify ok ({matched} signed entry/entries; "
        f"regions={sorted(regions_seen)}; key fingerprint matched)."
    )
    return report


def _fail_verify(report: VerifyReport, code: int, msg: str) -> VerifyReport:
    report.ok = False
    report.exit_code = code
    report.messages.append(msg)
    return report


# -----------------------------------------------------------------------------
# CLI.
# -----------------------------------------------------------------------------


def _resolve_signing_key(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    env = os.environ.get("HEREFOREVER_ATTESTATION_PRIVATE_KEY")
    if env:
        return Path(env)
    raise SystemExit(
        "cryptoshred run requires --signing-key <pem> or "
        "HEREFOREVER_ATTESTATION_PRIVATE_KEY env var."
    )


def _resolve_attestation_pubkey(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    env = os.environ.get("HEREFOREVER_ATTESTATION_PUBLIC_KEY")
    if env:
        return Path(env)
    # Default to the archive-spec repo-root governance path.
    default = Path(__file__).resolve().parent.parent.parent / "governance" / "attestation-key.pem"
    if default.exists():
        return default
    raise SystemExit(
        "cryptoshred verify requires --attestation-pubkey <pem> or "
        "HEREFOREVER_ATTESTATION_PUBLIC_KEY env var (no "
        "governance/attestation-key.pem found)."
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="cryptoshred",
        description="Run or verify a cryptoshred trigger (SPEC §9).",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="append a cryptoshred-audit entry")
    p_run.add_argument("--archive", type=Path, required=True)
    p_run.add_argument(
        "--trigger",
        required=True,
        choices=["family_revocation", "legal_order", "subject_authorized_in_life"],
    )
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument(
        "--signing-key",
        type=Path,
        default=None,
        help="path to attestation private-key PEM (else $HEREFOREVER_ATTESTATION_PRIVATE_KEY)",
    )
    p_run.add_argument(
        "--regions",
        type=lambda s: [r.strip() for r in s.split(",") if r.strip()],
        default=None,
        help="comma-separated region list (default: us-east-1,us-west-2,eu-central-1)",
    )

    p_verify = sub.add_parser("verify", help="verify cryptoshred log")
    p_verify.add_argument("--archive", type=Path, required=True)
    p_verify.add_argument(
        "--pubkey-fingerprint",
        required=True,
        help="hex SHA-256 fingerprint of the subject's pre-shred consent pubkey",
    )
    p_verify.add_argument(
        "--attestation-pubkey",
        type=Path,
        default=None,
        help="path to attestation public-key PEM (default: governance/attestation-key.pem)",
    )
    p_verify.add_argument(
        "--required-regions",
        type=lambda s: [r.strip() for r in s.split(",") if r.strip()],
        default=None,
        help="comma-separated required region list (default: us-east-1,us-west-2,eu-central-1)",
    )

    args = parser.parse_args(argv)

    if args.cmd == "run":
        signing_key = _resolve_signing_key(args.signing_key)
        report = run_shred(
            args.archive,
            trigger=args.trigger,
            dry_run=args.dry_run,
            signing_key_pem=signing_key,
            regions=args.regions,
        )
        report.write(sys.stderr if not report.ok else sys.stdout)
        return report.exit_code

    if args.cmd == "verify":
        pub_pem = _resolve_attestation_pubkey(args.attestation_pubkey)
        vreport = verify_shred(
            args.archive,
            pubkey_fingerprint=args.pubkey_fingerprint,
            attestation_pubkey_pem=pub_pem,
            required_regions=args.required_regions,
        )
        vreport.write(sys.stderr if not vreport.ok else sys.stdout)
        return vreport.exit_code

    parser.print_help()
    return EXIT_GENERIC
