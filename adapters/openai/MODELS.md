# adapters/openai — model choices

Phase 1 default-model selections for this adapter. Reviewed annually by
ADR when the frontier moves.

## Completion

| Role        | Provider-qualified id | Notes                                     |
| ----------- | --------------------- | ----------------------------------------- |
| Default     | `gpt-5`               | Provider-swap counterpart for anthropic.  |
| High-fidelity | `gpt-5`             | Same — OpenAI's top tier at v1.0 cut.     |

The adapter does **not** hardcode a default; callers pass `model=`
explicitly. Persona / eval manifests are where the pin lives so
re-runs are reproducible.

## Embedding

| Role    | Provider-qualified id     | Dimensions |
| ------- | ------------------------- | ---------- |
| Default | `text-embedding-3-small`  | 1536       |
| High-fidelity | `text-embedding-3-large` | 3072   |

## Judge

Structured-completion judge. Uses `temperature=0` and
`max_output_tokens=512`.

## Changing these defaults

1. Open an ADR noting the new default-model id.
2. Update this file and any eval manifests that pin the old id.
3. Re-run the round-trip and provider-swap evals on the new baseline.
