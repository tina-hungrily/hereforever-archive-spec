# Synthetic Subject

A complete, fictional HereForEver archive used as the canonical CI eval
target. Zero real-person data, ever. See `PROVENANCE.md` for the
attestation rules and per-file CC0 source table.

## The subject

**Eleanor Quill** — a wholly fictional retired keeper of the (also
fictional) Cottongrass Point lighthouse. Original CC0-dedicated text
authored by HereForEver; not based on any real person. See
`persona.json` for the full persona prompt and the fictional-biography
disclosure.

## Layout

```
synthetic-subject/
├── PROVENANCE.md              # CC0 source + SHA-256 table (CI gate)
├── README.md                  # this file
├── build.py                   # deterministic builder (CI also re-runs it)
├── manifest.json              # Merkle root + per-file leaves (SPEC §6)
├── persona.json               # subject persona prompt + retrieval config
├── transcripts/
│   └── responses.jsonl        # 6 text-only responses, 2 sessions
├── consent/
│   ├── envelopes.jsonl        # 1 intake + 2 session reaffirmations
│   └── signatures/            # detached Ed25519 sigs, raw 64 bytes each
├── embeddings/
│   └── synthetic--stub-embed-v1.jsonl   # dim=64 stub embeddings
├── keys/
│   ├── consent-pubkey.pem
│   ├── consent-privkey.pem    # intentionally published — see keys/README.md
│   └── README.md
└── cryptoshred-log.jsonl      # empty (intact archive)
```

## What's NOT here (Phase 1)

- `audio/master/` and `audio/stream/` — text-only Phase 1.
- `photos/original/` and `photos/derived/` — text-only Phase 1.

Both are deferred to HER-12.1 pending counsel-grade CC0 sourcing review
on real LibriVox and Wikimedia Commons assets. See `PROVENANCE.md` for
the rationale.

## Rebuilding

```bash
# Install Phase 1 tool deps (one-time).
pip install -e archive-spec/tools/[test]

# Rebuild the archive byte-for-byte.
python archive-spec/examples/synthetic-subject/build.py

# Verify the archive (Merkle + consent signatures).
python archive-spec/tools/verify-archive archive-spec/examples/synthetic-subject

# Assert byte-equality (what CI does).
python archive-spec/examples/synthetic-subject/build.py --check
```

`build.py` is fully deterministic: every UUID is derived from a fixed
seed (UUIDv4-shaped via SHA-256), the keypair is derived from a
checked-in 32-byte seed, every timestamp is pinned to
`2026-04-16T00:00:00Z`, and every JSON write is canonical. Running the
script on any CPython ≥ 3.11 reproduces the archive byte-for-byte —
including `manifest.json :: merkle_root`.

## Why this is checked into the repo

A public CI eval suite needs a public archive to evaluate against. We
cannot use a real subject's data (consent posture, see internal
[HER-5](https://example.invalid/HER/issues/HER-5)). A fictional subject
locks our CI eval surface in the open and makes the v1.0 evals
reproducible by anyone who clones this repo.

## Why the synthetic private key is published

The synthetic subject is fictional and has no secrets. We publish both
halves of the consent keypair so that anyone can re-sign envelopes
locally and prove the archive is byte-deterministic. Real subjects'
private keys are NEVER published — see `SPEC.md §7` and the production
consent flow. The published-key pattern here mirrors the way
cryptography test vectors publish their inputs.
