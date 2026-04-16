# adapters/anthropic

Reference adapter targeting the Anthropic API.

**Status:** Phase 1 — implemented (HER-11).

Implements `complete / embed / judge` per `adapters/INTERFACE.md`.
Stdlib-only HTTP (no `anthropic`/`requests` dep). Default completion
model and embedding model are pinned per release in `MODELS.md`;
adapter code does not hardcode a choice.

## Configuration

| Env var               | Purpose                                                  |
| --------------------- | -------------------------------------------------------- |
| `ANTHROPIC_API_KEY`   | Required for `complete` / `judge`.                       |
| `VOYAGE_API_KEY`      | Enables `embed` via Voyage AI. Absent ⇒ `embed` raises   |
|                       | `NotImplementedError` with cross-adapter-pairing advice. |

## Embedding

Anthropic exposes no native `/v1/embeddings` route. See `MODELS.md`
for the Voyage-AI-via-partner-key arrangement.
