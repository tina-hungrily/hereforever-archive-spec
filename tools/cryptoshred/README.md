# tools/cryptoshred

**Status:** Phase 1 — shipped (audit-log-only; see **Phase 1 note** below).

## Purpose

Two operations:

1. **Run** a cryptoshred trigger — build + sign the
   cryptoshred-audit entry per `SPEC.md` §5.5, append it to
   `cryptoshred-log.jsonl`, and flip
   `manifest.cryptoshred_status` to `shredded`.
2. **Verify** that a previously-recorded shred event is internally
   consistent, signed by the expected attestation key, and complete
   (every required region + the subject's pre-shred key fingerprint).

## Usage

```bash
cryptoshred run \
  --archive <archive-root> \
  --trigger family_revocation|legal_order|subject_authorized_in_life \
  [--dry-run] \
  [--signing-key <pem>] \        # else $HEREFOREVER_ATTESTATION_PRIVATE_KEY
  [--regions us-east-1,us-west-2,eu-central-1]

cryptoshred verify \
  --archive <archive-root> \
  --pubkey-fingerprint <hex sha256> \
  [--attestation-pubkey <pem>] \  # else governance/attestation-key.pem
  [--required-regions us-east-1,us-west-2,eu-central-1]
```

`--dry-run` performs every step except actually writing to the archive.
The audit-log entry is printed to stdout so the CI
`cryptoshred-dry-run.yaml` eval can assert on it. Exit code is the same
as a non-dry run.

## Phase 1 note — audit-log-only

Phase 1 `run` writes + signs the audit entry and flips
`manifest.cryptoshred_status`. It does **not** call into a real HSM or
destroy KEK material. Real KEK destruction is Phase 2 (HSM integration
+ regional-replica pruning + post-destruction smoke checks). The
intentional scope is recorded in the audit entry's
`extensions.phase == "1-audit-only"` field, and the behaviour matches
the SPEC §9 data shape exactly so Phase 2 work is a backend-only
change.

## Exit codes

| Code | Meaning                                                              |
| ---- | -------------------------------------------------------------------- |
| `0`  | Success (`run` completed; `verify` confirmed integrity).             |
| `1`  | Other error (I/O, malformed JSON, missing inputs, bad arguments).    |
| `2`  | `verify`: signature verification failed for one or more entries.     |
| `3`  | `verify`: audit log missing one or more required regions.            |
| `4`  | `verify`: pre-shred key fingerprint absent from every entry.         |
| `5`  | `verify`: no audit entries at all.                                   |

## Family-runnable verification

The `verify` subcommand is intended for family members and stewards. It
takes the subject's pre-shred public-key fingerprint (which the family
retained at intake) plus the audit log, and confirms the destruction
trace is complete. See `SPEC.md` §9.4.

## Key custody

- The attestation **private** key is required by `run`; load it via
  `--signing-key <pem>` or `$HEREFOREVER_ATTESTATION_PRIVATE_KEY`.
- The attestation **public** key is required by `verify`; load it via
  `--attestation-pubkey <pem>`, `$HEREFOREVER_ATTESTATION_PUBLIC_KEY`,
  or the default path `governance/attestation-key.pem` (Phase 2 ships
  the real key; Phase 1 leaves a placeholder).
