# adapters/stub

Deterministic test stub used by CI evals.

**Status:** Phase 1 — implementation pending.

Implements `complete / embed / judge` per `adapters/INTERFACE.md` with
canned outputs keyed by `(model, hash(messages))`. Used by:

- `evals/cryptoshred-dry-run.yaml` (deterministic by design — no LLM
  variability allowed in the cryptoshred path).
- Any test where a real network call would make CI flaky.

The stub MUST NOT be used as a fallback at runtime. It is a CI/test
artifact only.
