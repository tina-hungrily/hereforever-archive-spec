# tools/verify-archive

**Status:** Phase 1 — implementation pending. CLI contract documented
here so adapter / eval authors can write against it.

## Purpose

Verify that a HereForEver archive on disk is intact:

1. Recompute the SHA-256 Merkle tree per `SPEC.md` §6.
2. Compare the recomputed root to `manifest.json.merkle_root`.
3. For each consent envelope in `consent/envelopes.jsonl`, verify the
   signatures in `consent/signatures/<envelope-id>.sig` against the
   pubkey in `keys/consent-pubkey.pem`.

Exit `0` if intact; non-zero with a structured report otherwise.

## Usage

```bash
verify-archive [--allow-regenerable-mismatch] <archive-root>
```

`--allow-regenerable-mismatch` treats `manifest.json.leaves[].regenerable
== true` mismatches as warnings (see `SPEC.md` §6.3).

## Exit codes

| Code | Meaning                                                              |
| ---- | -------------------------------------------------------------------- |
| `0`  | Archive intact.                                                      |
| `2`  | Merkle root mismatch (non-regenerable leaf differs).                 |
| `3`  | Consent signature verification failed for one or more envelopes.     |
| `4`  | Manifest schema-version unsupported by this verifier.                |
| `1`  | Other error (I/O, malformed JSON, missing files).                    |
