# ADR-0002: Ed25519 for consent signatures (v1.0)

- **Status:** Accepted
- **Date:** 2026-04-16
- **Approvers:** HereForEver CTO; HereForEver CEO (sign-off recorded on
  internal HER-9 issue, 2026-04-16, with the post-quantum amendment
  recorded as ADR-0005).
- **One-way door?** Partially — the choice of primitive is reversible
  via the migration path described in ADR-0005. The choice to *bind*
  consent envelopes to a public-key signature scheme at all is a one-way
  door for v1.0.

## Context

Consent envelopes (`SPEC.md` §4.4, §5.4, §7) are the load-bearing
artifact for "this person agreed to be captured under these terms." A
consent envelope without a verifiable signature is not consent — it is
just a JSON file we wrote down. The signature must be:

- Verifiable by anyone with the public key, decades into the future.
- Compact enough to ship with every archive.
- Implementable in any language a steward might use.
- Resistant to known classical attacks at the standard 128-bit security
  bar.

## Decision

Use Ed25519 (RFC 8032) as the v1.0 consent-signature algorithm,
identified by `alg = "ed25519"` in the `Signature` object.

The signing payload is the canonical-JSON serialization (RFC 8785) of
the envelope with the `signatures` field set to `[]`.

Public keys are checked into the archive at
`<subject>/keys/consent-pubkey.pem` and identified in `Signature.key_id`
by the hex-encoded SHA-256 fingerprint of the raw 32-byte public key.

The `Signature` field is an **array** of signatures, not a scalar. This
allows additional signatures (hybrid post-quantum, replacement keys) to
be added in-place without a schema-major bump.

## Alternatives considered

- **ECDSA-P256.** Rejected — pervasive but historically prone to
  implementation bugs (nonce reuse). Ed25519's deterministic signing
  removes a class of failure modes.
- **RSA-3072.** Rejected — large keys, large signatures, slower verify.
  The compactness of Ed25519 matters when an archive contains thousands
  of signed envelopes.
- **Ship a hybrid (Ed25519 + ML-DSA) at v1.0 immediately.** Rejected as
  premature for v1.0 *primitive selection* — ML-DSA is standardized but
  implementations are still maturing as of early 2026. The
  array-of-signatures schema design preserves the upgrade path; see
  ADR-0005 for the migration playbook.

## Consequences

Intended:
- Consent verification is fast, well-understood, implementable in any
  modern language without exotic dependencies.
- Archives written today verify decades from now using a primitive that
  is widely deployed.

Accepted:
- The 80-year endowment horizon exposes us to long-term post-quantum
  risk. ADR-0005 documents the migration playbook; the schema design
  here makes that migration in-MAJOR.
- We commit to the canonical-JSON RFC 8785 serialization as the signing
  payload basis, locking us into JSON canonicalization complexity for
  the lifetime of v1.0.

## References

- `SPEC.md` §4.4, §5.4, §7
- ADR-0005 (post-quantum migration playbook)
- RFC 8032 (Ed25519); RFC 8785 (Canonical JSON).
