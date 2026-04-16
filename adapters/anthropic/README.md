# adapters/anthropic

Reference adapter targeting the Anthropic API.

**Status:** Phase 1 — implementation pending.

Implements `complete / embed / judge` per `adapters/INTERFACE.md`.
Default model: most-recent Claude family Sonnet/Opus class
(provider-qualified id pinned in adapter config; never hardcoded).
Embedding model: documented per release in this adapter's `MODELS.md`.

Configuration via env: `ANTHROPIC_API_KEY`.
