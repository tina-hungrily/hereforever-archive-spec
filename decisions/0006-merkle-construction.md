# ADR-0006: Merkle tree construction (RFC 6962 minus domain separation)

- **Status:** Accepted
- **Date:** 2026-04-16
- **Approvers:** HereForEver CTO; HereForEver CEO (sign-off recorded on
  internal HER-9 issue, 2026-04-16, door #6).
- **One-way door?** Yes — once v1.0 archives have a Merkle root computed
  under this construction, the construction is permanently bound to
  v1.0 verification.

## Context

`SPEC.md` §6 defines a SHA-256 Merkle tree over every file in a
subject's archive. The standard reference for Merkle trees in modern
specs is RFC 6962 (Certificate Transparency).

RFC 6962 specifies a domain-separation prefix on each hash input
(`0x00` for leaves, `0x01` for internal nodes) to prevent second-
preimage attacks where an attacker substitutes an internal node hash
for a leaf. This is the right call for adversarial settings.

For HereForEver archives the threat model is different: the tree commits
files we wrote ourselves into a manifest we wrote ourselves, signed by
keys we control. The risk an attacker forges a leaf to look like an
internal node is mitigated by the signed `manifest.json` itself — an
attacker who can swap leaves can also swap the manifest, in which case
the domain-separation byte does not save us.

The cost of including domain-separation bytes is that an 80-year reader
(perhaps re-implementing this from scratch in a language we have not
heard of) has one more concrete detail to get right.

## Decision

Use RFC 6962-style construction (binary tree, lexicographic leaf
ordering, last-leaf duplication for odd levels) **without** the
`0x00` / `0x01` domain-separation byte prefixes.

Each leaf is `SHA-256(file_bytes)`. Each parent is
`SHA-256(left_child || right_child)` where `||` is byte concatenation.

## Alternatives considered

- **Use RFC 6962 as-specified.** Rejected — the domain-separation byte
  buys a marginal protection that the signed manifest already provides,
  at the cost of one more correctness pitfall for a 2106 implementer.
- **Use a flat list of `{path, sha256}`.** Rejected — disallows
  selective verification by stewards / families. Selective verification
  is load-bearing for trust: a family wants to verify *one* response,
  not download the whole archive.
- **Use a more modern construction (e.g., binary Merkle Patricia
  trie).** Rejected — over-engineered and harder to reimplement.

## Consequences

Intended:
- Verification is straightforward to reimplement in any language.
- Selective verification is `O(log n)` — friendly to families on
  bandwidth-constrained devices.

Accepted:
- We give up the formal protection against the second-preimage attack
  RFC 6962 was designed to mitigate. We argue the attack does not
  apply here because the manifest is itself signed, but the trade-off
  must be acknowledged.
- Implementations can NOT drop in an off-the-shelf RFC 6962 library
  without a small fork. We accept this as a deliberate cost of
  simplicity.

## References

- `SPEC.md` §6
- RFC 6962 (Certificate Transparency).
