# adapters/ollama — model choices

Phase 1 open-weights defaults. Per ADR-0010 these MUST be reviewed
annually and updated by ADR when the open-weights frontier moves.

## Completion

| Role      | Provider-qualified id     | Notes                                   |
| --------- | ------------------------- | --------------------------------------- |
| Default   | `llama3.1:8b-instruct`    | Fits in ≤ 24 GiB VRAM on a consumer GPU. |
| Fallback  | Any chat-completions-compatible local id served by the endpoint. | Stewards override via `OLLAMA_DEFAULT_MODEL`. |

Selection criterion (ADR-0010): highest-quality openly-licensed
instruction-tuned chat model that runs in ≤ 24 GiB VRAM on a consumer
GPU — chosen so a steward with a single commodity card can keep a
twin alive in a post-frontier-lab world.

## Embedding

Two-step resolution:

1. **Server route.** `POST $OLLAMA_BASE_URL/v1/embeddings`. Ollama
   exposes this; llama.cpp HTTP server as of 2026-04 does not.
2. **Fallback.** CPU-runnable sentence-transformers:

   | Role    | Provider-qualified id                         | Dimensions |
   | ------- | --------------------------------------------- | ---------- |
   | Default | `sentence-transformers/all-MiniLM-L6-v2`      | 384        |

   The fallback is pulled in only when the
   `archive-spec-tools[adapters-openweights]` extra is installed. If
   the fallback is triggered without the extra, the adapter raises a
   clear error — we do not silently degrade to the stub.

## Judge

Structured-completion judge (same shape as anthropic/openai). Open-
weights judges are lower-fidelity than frontier; this is expected per
ADR-0010 and the open-weights-liveness eval does not grade judge
output.

## Changing these defaults

1. Open an ADR noting the new default-model id. The ADR MUST justify
   the ≤ 24 GiB VRAM target still holds.
2. Update this file.
3. Re-run `evals/open-weights-liveness.yaml` (HER-13) on the new
   default.
