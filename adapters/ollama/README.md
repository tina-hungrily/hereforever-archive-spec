# adapters/ollama

Reference open-weights adapter targeting any local OpenAI-compatible
chat-completions endpoint (Ollama, llama.cpp HTTP server, vLLM with
`--api`, LM Studio, etc.).

**Status:** Phase 1 — implementation pending.

This adapter is **required** at v1.0 per ADR-0010. It exists so that a
steward who inherits a HereForEver archive can still produce *some*
twin from the archive alone, without dependence on any specific
private-company SaaS API.

## Why this exists

Both `adapters/anthropic/` and `adapters/openai/` target private
companies. Over the 80-year endowment horizon (`SPEC.md` §2.4) the
probability that at least one — and over long enough timelines, both —
exit the conversational-AI space is non-trivial. The open-weights
adapter is the durability backstop.

## Eval scope

The open-weights adapter is required to **run** on the synthetic
subject. It is **excluded** from the ≤ 5% provider-swap fidelity bound;
its CI gate is `evals/open-weights-liveness.yaml`. See `SPEC.md` §10.3.

## Configuration

| Env var                | Purpose                                               |
| ---------------------- | ----------------------------------------------------- |
| `OLLAMA_BASE_URL`      | Base URL of the OpenAI-compatible endpoint.           |
| `OLLAMA_DEFAULT_MODEL` | Model id to use by default; reviewed annually by ADR. |

## Embedding fallback

Some open-weights serving stacks expose `/v1/chat/completions` but not
`/v1/embeddings`. When that is the case this adapter MUST fall back to
a CPU-runnable sentence-transformers model bundled with the adapter
(documented in this directory's `MODELS.md`). See ADR-0010
"Consequences."
