# adapters/openai

Reference adapter targeting the OpenAI API.

**Status:** Phase 1 — implemented (HER-11).

Implements `complete / embed / judge` per `adapters/INTERFACE.md`.
Stdlib-only HTTP (no `openai`/`requests` dep). Used as the swap
counterpart in the provider-swap eval (`SPEC.md` §10.3).

## Configuration

| Env var                 | Purpose                                            |
| ----------------------- | -------------------------------------------------- |
| `OPENAI_API_KEY`        | Required.                                          |
| `OPENAI_BASE_URL`       | Overrides the default API host (e.g. Azure, proxy).|
| `OPENAI_ORGANIZATION`   | Optional `OpenAI-Organization` header.             |
| `OPENAI_PROJECT`        | Optional `OpenAI-Project` header.                  |

Default models live in `MODELS.md`. Adapter code does not hardcode a
choice.
