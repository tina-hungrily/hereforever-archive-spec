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
- Eval YAML manifests + runner; baselines deterministic; CI gate live
  for `round-trip`, `provider-swap`, `cryptoshred-dry-run`,
  `open-weights-liveness` (the latter excluded from the ≤ 5%
  provider-swap bound per ADR-0010).
- Release-gate (`normative` mode) workflow that runs the §10.3 evals
  against the spec-named adapters when SaaS API keys / an Ollama
  endpoint are present.
