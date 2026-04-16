# HereForEver Archive Format

> An open, durable specification for conversational archives that outlive their authors —
> and the company that captured them.

This repository is the **canonical specification** for the HereForEver archive format,
the rebuild scripts, the cryptoshred audit-log format, and the evals that prove an
archive can be re-hydrated into a faithful chat twin without HereForEver, Inc. in the
loop.

## What is in this repo?

| Path                          | What it is                                                                 |
| ----------------------------- | -------------------------------------------------------------------------- |
| [`SPEC.md`](./SPEC.md)        | The canonical, versioned archive-format specification. Start here.         |
| [`schema/`](./schema/)        | Machine-readable JSON Schemas for every archive object.                    |
| [`tools/`](./tools/)          | Standalone scripts to verify, rehydrate, and chat with an archive.         |
| [`adapters/`](./adapters/)    | Reference LLM adapters (Anthropic, OpenAI, Ollama-class open-weights, stub). |
| [`evals/`](./evals/)          | Round-trip, provider-swap, and cryptoshred dry-run evals (CI-runnable).    |
| [`examples/`](./examples/)    | Synthetic subject — a complete archive with **zero real-person data**.     |
| [`decisions/`](./decisions/)  | ADR-style decision log. Every one-way door is recorded here.               |
| [`governance/`](./governance/)| Change policy, approver rules, successor procedure.                        |

## Why does this exist?

HereForEver promises **life in perpetuity**: a conversational twin that loved ones can
talk to forever. That promise depends on three things being true even if HereForEver,
Inc. ceases to exist:

1. **The archive itself outlives us.** Files on disk remain readable for ≥80 years.
2. **The format is open.** Anyone with the archive can rebuild a twin. No proprietary
   tooling, no closed-source magic, no API key from a defunct company.
3. **Cryptoshredding is honest.** When a family or court orders deletion, the deletion
   is verifiable by anyone — not just by us.

This spec is the contract that makes those three promises auditable.

## Quickstart

```bash
git clone <this repo>
cd archive-spec

# 1. Verify the synthetic archive's integrity (Merkle tree + consent signatures)
python tools/verify-archive examples/synthetic-subject/

# 2. Rehydrate it into a local Postgres + pgvector + object store
python tools/rehydrate-corpus --archive examples/synthetic-subject/ --target ./tmp/

# 3. Chat with the synthetic twin (default adapter: Anthropic; --adapter to swap)
python tools/twin-chat --corpus ./tmp/ --adapter anthropic
```

Four commands, no HereForEver-only dependencies. If a step requires a HereForEver-only
binary, **the spec has failed**. File an issue.

## Status

- **Phase 1 (this version):** synthetic-subject only. Spec, schemas, tools, adapters,
  CI evals. Lifts the endowment-pricing hard gate from the product-side design.
- **Phase 2 (post first real subject):** steward hand-off appendix is populated, after
  HereForEver counsel signs the legal-instrument shape.

See [`CHANGELOG.md`](./CHANGELOG.md) and [`decisions/`](./decisions/) for history.

## Governance

This is an **80-year-horizon** spec. Changes that break a `v1.0` archive are rejected
unless they ship a bidirectional transformer and an update to the deprecation table in
[`SPEC.md` §2](./SPEC.md). See [`governance/CHANGE-POLICY.md`](./governance/CHANGE-POLICY.md)
for approver rules, deprecation windows, and the successor procedure for when an
approver becomes unavailable.

## License

Apache-2.0. See [`LICENSE`](./LICENSE) and [`NOTICE`](./NOTICE).

The Apache patent grant is load-bearing for stewards and forkers — if HereForEver, Inc.
goes away, we want our successors to inherit a clean patent posture so they can keep
running archives without litigation risk.

## Related

This spec was authored against the internal HereForEver design records:
[HER-2 plan](https://example.invalid/HER/issues/HER-2) (corpus + capture invariants),
[HER-6 plan](https://example.invalid/HER/issues/HER-6) (durability model + 80-year endowment),
[HER-9 plan](https://example.invalid/HER/issues/HER-9) (this repo's plan).

Those links are internal and may not resolve from outside HereForEver. The spec itself
is self-contained and does not depend on them.
