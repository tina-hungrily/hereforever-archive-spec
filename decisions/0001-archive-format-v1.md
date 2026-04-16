# ADR-0001: Publish a versioned archive format at all

- **Status:** Accepted
- **Date:** 2026-04-16
- **Approvers:** HereForEver CTO; HereForEver CEO (sign-off recorded on
  internal HER-9 issue, 2026-04-16).
- **One-way door?** Yes — once a v1.0 archive exists in the wild, the
  format is permanently public and committed-to.

## Context

HereForEver promises "life in perpetuity": a conversational twin that a
family can interact with for the lifetime of an endowment, currently
modelled at 80 years (see internal [HER-6](https://example.invalid/HER/issues/HER-6)).

That promise depends on the archive being readable even if HereForEver,
Inc. ceases to exist. Three options were considered:

1. Keep the format internal and rely on contractual continuity (steward
   inherits the format alongside the archive).
2. Publish the format externally as a versioned, governance-bound
   specification.
3. Publish only the schemas, not the rebuild scripts or evals.

## Decision

Publish a fully-versioned archive-format specification — including
schemas, rebuild scripts, reference adapters, and CI evals — in a public
GitHub repository under an Apache-2.0 license, governed by
`governance/CHANGE-POLICY.md`.

## Alternatives considered

- **Option 1 (internal-only)** — Rejected. A steward inheriting an
  archive plus an undocumented format is functionally inheriting nothing.
  Durability of the *format itself* is the load-bearing promise; we
  cannot make that promise without making it auditable.
- **Option 3 (schemas only)** — Rejected. Schemas without rebuild scripts
  leave a steward needing to reverse-engineer the rehydration pipeline —
  which would not happen in practice and would compromise the promise.

## Consequences

Intended:
- Stewards (and forkers) inherit a complete, runnable handover package.
- The format becomes a durability promise that is verifiable by anyone,
  not just by HereForEver.
- The synthetic-subject example becomes a permanent regression suite.

Accepted:
- The format is now governed by a public process; we cannot quietly
  amend it. See `governance/CHANGE-POLICY.md`.
- Any change that breaks a v1.0 archive requires a bidirectional
  transformer in the same release tag (CHANGE-POLICY.md §4.3).
- Synthetic-subject content must be CC0 — see ADR `0009`'s eventual
  successor or `examples/synthetic-subject/PROVENANCE.md`.

## References

- `SPEC.md` (entire document)
- `governance/CHANGE-POLICY.md`
- Internal: HER-2 §10.8 endowment-pricing hard gate; HER-6 §6.1
  durability gate; HER-9 plan + sign-off comment.
