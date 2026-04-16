# adapters/stub

Deterministic test stub used by CI evals.

**Status:** Phase 1 — implemented (HER-11).

Implements `complete / embed / judge` per `adapters/INTERFACE.md`.
Request hashes use the RFC 8785 canonical form of
`{"model": model, "messages": messages}` (same canonicalizer the
archive manifests use), so the same (model, messages) pair always
produces the same lookup key. Canned outputs are keyed by
`(model, hash(canonical_request))`.

Used by:

- `evals/cryptoshred-dry-run.yaml` (deterministic by design — no LLM
  variability allowed in the cryptoshred path).
- Any test where a real network call would make CI flaky.

The stub MUST NOT be used as a fallback at runtime. It is a CI/test
artifact only.

## Canned overlay

Callers can pin byte-exact outputs by constructing the adapter with a
canned dict — or pointing the `STUB_ADAPTER_CANNED` env var at a JSON
file of the shape:

```json
[
  {"model": "m-id", "hash": "<sha256 hex>", "text": "canned response"}
]
```

Misses fall through to a deterministic echo shape
(`[stub:<model>] echo: <last-user-text>`). The echo prefix is
load-bearing for the twin-chat test suite.
