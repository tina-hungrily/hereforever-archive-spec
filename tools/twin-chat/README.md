# tools/twin-chat

**Status:** Phase 1 — implementation pending.

## Purpose

Minimal chat REPL backed by:

- Hybrid retrieval: pgvector top-k + Postgres FTS (matches the product
  side's design in internal [HER-2 §5](https://example.invalid/HER/issues/HER-2)).
- Per-subject persona prompt assembled from `persona.json`.
- An LLM adapter from `adapters/`.

## Usage

```bash
twin-chat \
  --corpus <rehydrated-target-dir> \
  [--adapter anthropic|openai|ollama|stub] \
  [--model <provider-qualified-model-id>]
```

## Refusal rules

The product-side hard-coded refusal rules (no impersonation outside
declared scopes, no medical/legal advice the subject did not authorize,
etc. — see internal HER-2 §5) ship as defaults in this tool. Stewards
MAY tighten but MUST NOT silently disable.
