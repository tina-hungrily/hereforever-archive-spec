# Changelog

All notable changes to the HereForEver Archive Format spec are recorded here.
This format adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
and to the deprecation rules described in [`SPEC.md` §2](./SPEC.md).

## [Unreleased]

Initial Phase 1 scaffold of the public archive-format specification.

### Added
- `SPEC.md` sections 1–10 + §13 (canonical archive contract).
- JSON Schemas for manifest, response, chunk, consent envelope, and cryptoshred
  audit-log entries (`schema/`).
- Synthetic-subject skeleton with `PROVENANCE.md` enforcement (`examples/synthetic-subject/`).
- ADRs `0001` (archive format v1), `0002` (Ed25519 consent signatures),
  `0005` (post-quantum migration playbook), `0010` (open-weights adapter).
- Governance change-policy v1 with successor procedure (`governance/CHANGE-POLICY.md`).
- CI workflow stub (`.github/workflows/ci.yml`).

### Pending before `v1.0` tag
- Implementations of `tools/verify-archive`, `tools/rehydrate-corpus`,
  `tools/twin-chat`, `tools/cryptoshred`.
- Reference adapters in `adapters/anthropic/`, `adapters/openai/`,
  `adapters/ollama/`, `adapters/stub/`.
- Synthetic-subject content (audio, transcripts, photos, consent envelopes,
  embeddings) with full PROVENANCE entries.
- All three evals green in CI: round-trip ≤2%, provider-swap ≤5%, cryptoshred
  dry-run on three triggers.
