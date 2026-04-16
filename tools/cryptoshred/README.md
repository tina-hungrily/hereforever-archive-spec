# tools/cryptoshred

**Status:** Phase 1 — implementation pending.

## Purpose

Two operations:

1. **Run** a cryptoshred trigger — destroy the per-subject KEK in all
   regions and append a signed entry to `cryptoshred-log.jsonl` per
   `SPEC.md` §9.
2. **Verify** that a previously-recorded shred event is internally
   consistent and that the audit signature chain is valid.

## Usage

```bash
cryptoshred run \
  --archive <archive-root> \
  --trigger family_revocation|legal_order|subject_authorized_in_life \
  [--dry-run]

cryptoshred verify \
  --archive <archive-root> \
  --pubkey-fingerprint <hex sha256>
```

`--dry-run` performs every step except actually destroying KEK material.
The audit-log entry is computed deterministically and exit code is the
same as a non-dry run; this is what the CI `cryptoshred-dry-run.yaml`
eval invokes.

## Family-runnable verification

The `verify` subcommand is intended for family members and stewards. It
takes the subject's pre-shred public-key fingerprint (which the family
retained at intake) plus the audit log, and confirms the destruction
trace is complete. See `SPEC.md` §9.4.
