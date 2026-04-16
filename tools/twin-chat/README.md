# tools/twin-chat

**Status:** Phase 1 — shipped.

## Purpose

Minimal chat REPL backed by:

- **Hybrid retrieval** — dense cosine top-k over the stored embedding
  vectors, fused (reciprocal-rank) with a SQLite FTS5 keyword hit.
  Matches the product side's design in internal
  [HER-2 §5](https://example.invalid/HER/issues/HER-2).
- Per-subject persona prompt assembled from `persona.json`.
- An LLM adapter from `adapters/` — resolved dynamically; falls back to
  a deterministic in-tree stub when the sibling `adapters/` package is
  not yet built (HER-11).

## Usage

```bash
# REPL.
twin-chat \
  --corpus <rehydrated-target-dir> \
  [--adapter anthropic|openai|ollama|stub] \
  [--model <provider-qualified-model-id>] \
  [--embed-model <model-id>]

# Single-prompt, non-interactive (CI-friendly).
twin-chat --corpus ./corpus --adapter stub --prompt "..."
```

The rehydrated target directory MUST contain both `corpus.db` (from
`rehydrate-corpus`) and `persona.json` (copied from the archive root).

## Refusal rules

The product-side hard-coded refusal rules (no impersonation outside
declared scopes, no medical/legal/financial advice the subject did not
authorize, self-harm tag-out — see internal HER-2 §5) ship as defaults
in this tool via `_common/refusal.py`. Stewards MAY tighten (e.g., by
subclassing `RefusalEngine`) but MUST NOT silently disable. A triggered
refusal returns a reply prefixed with `[refusal:<rule-id>]` so the
caller can distinguish a refusal from a model output without inspecting
free text.
