# Synthetic Subject

A complete, fictional HereForEver archive used as the canonical CI eval
target. Zero real-person data, ever. See `PROVENANCE.md` for the
attestation rules and asset table.

## Layout

Mirrors the per-subject layout in `SPEC.md` §3:

```
synthetic-subject/
├── PROVENANCE.md
├── README.md
├── manifest.json            # populated alongside content (Phase 1 follow-up)
├── persona.json             # subject persona prompt + retrieval config
├── audio/
├── transcripts/
├── photos/
├── consent/
├── embeddings/
├── keys/
└── cryptoshred-log.jsonl
```

## Status

Phase 1 scaffold ships the directory skeleton + `PROVENANCE.md` rules.
Synthetic content (a fictional ~30-min interview corpus, CC0 audio, CC0
photos, generated transcripts, deterministic embeddings, a generated
keypair) lands in a follow-up commit alongside the rebuild-tool
implementations.

## Why this is checked into the repo

A public CI eval suite needs a public archive to evaluate against. We
cannot use a real subject's data (consent posture, see internal
[HER-5](https://example.invalid/HER/issues/HER-5)). A fictional subject
locks our CI eval surface in the open and makes the v1.0 evals
reproducible by anyone who clones this repo.
