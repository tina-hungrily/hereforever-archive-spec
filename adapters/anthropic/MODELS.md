# adapters/anthropic — model choices

Phase 1 default-model selections for this adapter. Reviewed annually by
ADR when the frontier moves.

## Completion

| Role        | Provider-qualified id | Notes                                        |
| ----------- | --------------------- | -------------------------------------------- |
| Default     | `claude-sonnet-4-6`   | Balanced fidelity/cost. Round-trip baseline. |
| High-fidelity | `claude-opus-4-6`   | Eval re-judgement, hand-graded review runs.  |

The adapter does **not** hardcode a default; callers pass `model=`
explicitly. The ids listed here are the ones persona / eval configs
write into the corpus. Pinning lives in persona files and eval
manifests so a future re-run reproduces the exact model choice.

## Embedding

Anthropic exposes no native `/v1/embeddings` route. This adapter uses
**Voyage AI** when `VOYAGE_API_KEY` is set (Anthropic's recommended
embedding partner). Default model:

| Role    | Provider-qualified id | Dimensions |
| ------- | --------------------- | ---------- |
| Default | `voyage-3`            | 1024       |

If `VOYAGE_API_KEY` is absent, `embed()` raises `NotImplementedError`
with instructions to pair `anthropic/complete` with `openai/embed`,
`ollama/embed`, or `stub/embed`. All four adapters share the same
`Message` / `EmbedResult` types, so cross-adapter embedding is a
supported pattern.

## Judge

The judge is implemented as a structured `complete` call (JSON-object
response). See `adapter.py::_compose_judge_prompt`. Uses `temperature=0`
and `max_output_tokens=512`.

## Changing these defaults

Pinned by fixture / persona, not by the adapter. When the frontier moves:

1. Open an ADR noting the new default-model id.
2. Update this file and any eval manifests that pin the old id.
3. Re-run the round-trip and provider-swap evals on the new baseline.
