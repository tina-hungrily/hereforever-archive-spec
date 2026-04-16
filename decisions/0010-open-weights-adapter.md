# ADR-0010: Require an open-weights adapter at v1.0

- **Status:** Accepted
- **Date:** 2026-04-16
- **Approvers:** HereForEver CTO; HereForEver CEO (sign-off recorded on
  internal HER-9 issue, 2026-04-16, as the new door #10 added by CEO).
- **One-way door?** Yes — once v1.0 ships, the open-weights adapter is
  in the supported reference set and stewards may rely on it.

## Context

The Phase 1 plan originally proposed three v1.0 reference adapters:
`anthropic/`, `openai/`, and `stub/`. Both `anthropic/` and `openai/`
target private-company SaaS APIs. Over an 80-year endowment horizon the
probability that at least one (and over long enough timelines, both) of
these companies exits the conversational-AI space is non-trivial.

A steward who inherits a HereForEver archive must be able to rebuild
*some* twin from the archive alone, without dependence on any specific
company. The two SaaS adapters do not give us that: if both providers
are gone, the steward has the archive but no runnable adapter.

## Decision

`v1.0` MUST ship with at least one **open-weights** reference adapter
located at `adapters/ollama/`. The adapter wraps a local
OpenAI-compatible chat endpoint (Ollama exposes a
`/v1/chat/completions`-shape interface; equivalent runners — e.g.,
llama.cpp's HTTP server, vLLM's OpenAI-compatible mode — satisfy the
contract).

The open-weights adapter:

- MUST implement the same `complete / embed / judge` contract as the
  other reference adapters (`SPEC.md` §10.1).
- MUST run a CI eval (`evals/open-weights-liveness.yaml`) that asserts
  it produces non-empty output on the synthetic subject and that
  manifest verification still passes.
- IS **excluded** from the ≤ 5% provider-swap fidelity bound. Open-
  weights models will degrade more than frontier models against the
  fidelity suite; that is expected and acceptable. The bar is
  *liveness*, not *parity*.

The adapter MUST have a documented "default model" choice — initially
the highest-quality openly-licensed instruction-tuned chat model that
runs in ≤ 24 GiB VRAM (chosen so a steward with a single consumer GPU
can run it). The choice MUST be reviewed annually and updated by ADR
when the open-weights frontier moves.

## Alternatives considered

- **Skip open-weights at v1.0; add later.** Rejected — once families
  build expectations on the v1.0 adapter set, retroactively adding a
  required adapter is a stronger commitment. Better to commit at v1.0.
- **Embed model weights in the spec repo.** Rejected — model weights
  are large, license terms vary, and we should not pin a specific
  model file forever. The adapter targets a *protocol*, not a model.
- **Require parity with frontier models on the fidelity suite.**
  Rejected — would either force us to gate v1.0 on open-weights
  catching up to frontier (delays the gate-lift indefinitely) or to
  weaken the frontier eval bound (compromises the spec). The split
  bound (parity for frontier, liveness for open-weights) is the right
  trade.

## Consequences

Intended:
- A steward inheriting an archive in a post-frontier-lab world can
  still produce a twin. The twin will be lower-fidelity, but it will
  exist — and a lower-fidelity twin honors the durability promise
  better than no twin at all.
- The OpenAI-compatible chat-completions shape is widely supported by
  open-weights serving stacks; the adapter is not coupled to Ollama
  specifically.

Accepted:
- The open-weights frontier moves. The "default model" choice will need
  recurring ADR-bound updates. We accept the maintenance cost as the
  price of honesty.
- Some open-weights models lack high-quality embedding models. The
  adapter MUST handle the case where the local server provides
  completions but not embeddings (fallback: emit a warning and use a
  CPU-runnable sentence-transformers model bundled with the adapter
  as `embed`).

## References

- `SPEC.md` §10.2, §10.3
- ADR-0001 (publish a versioned archive format)
- Internal: HER-9 sign-off comment (2026-04-16) — door #10 addition.
