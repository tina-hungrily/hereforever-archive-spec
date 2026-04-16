# Synthetic Subject Provenance

This directory will hold a complete, fictional HereForEver archive used as
the canonical CI eval target. Per CEO sign-off (HER-9, 2026-04-16) every
asset checked in here MUST be CC0 (or otherwise public domain) with its
source recorded below.

## Provenance table

| Asset path | Source | License | SHA-256 | Notes |
| ---------- | ------ | ------- | ------- | ----- |
| _(none yet — synthetic content lands in a follow-up commit)_ |

## Rules (enforced by CI)

1. Every file under `examples/synthetic-subject/` (excluding `PROVENANCE.md`
   and `manifest.json`) MUST appear in the table above.
2. Every entry MUST cite a CC0 / public-domain source. If unsure, do not
   commit — pull from a known CC0 corpus (Wikimedia Commons CC0 set,
   LibriVox public-domain audio, government works, etc.).
3. Every entry's SHA-256 MUST match the on-disk file's hash.
4. The synthetic subject's persona MUST be obviously fictional. No real
   person's name, voice, photo, or biography may appear, even partially.

## Why this matters

A third-party copyright claim on a synthetic asset would poison an
Apache-2.0 repo and is hard to unwind post-v1.0 (`SPEC.md` §1.1 makes the
synthetic subject part of the canonical CI baseline). The provenance log
is a one-line audit trail that prevents that failure mode.

This is a **load-bearing** safety check, not paperwork. If a contributor
proposes adding an asset without a CC0 attestation, reviewers MUST
reject the contribution.

## Maintenance

This file is updated in the same commit that adds or removes a synthetic
asset. CI verifies (path) ↔ (table-entry) parity and rejects mismatches.
