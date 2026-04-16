# ADR-0005: Post-quantum signature migration playbook

- **Status:** Accepted
- **Date:** 2026-04-16
- **Approvers:** HereForEver CTO; HereForEver CEO (sign-off recorded on
  internal HER-9 issue, 2026-04-16, as the explicit amendment to door
  #5).
- **One-way door?** Yes — committing to a forward-compatible signature
  schema design at v1.0 is irreversible. The migration *trigger* is
  reversible; the *schema design that permits the migration* is not.

## Context

`SPEC.md` ships v1.0 with classical Ed25519 consent and attestation
signatures. The HereForEver durability promise is explicitly an 80-year
endowment horizon (internal [HER-6 §2.3](https://example.invalid/HER/issues/HER-6)).

Within that horizon, post-quantum cryptanalytic progress is plausible
to the point of being prudent to plan for. NIST's standardized PQ
signature schemes (ML-DSA, SLH-DSA) are known and increasingly deployed.
The conservative posture is:

1. Do not adopt PQ primitives prematurely (implementations still
   maturing, performance/size cost not justified by current threat).
2. Do design the schema so PQ primitives can be added in-place when the
   threat or the implementation maturity changes.

The CEO's amendment to v1.0 sign-off requires both a **reserved field**
in the consent envelope for hybrid / replacement signatures and a
**concrete migration playbook**. This ADR is that playbook.

## Decision

The `Signature` object (`SPEC.md` §7.2) is the canonical extensibility
point. The `signatures` field on consent envelopes (§5.4) and on
cryptoshred audit-log entries (§5.5) is an **array** of `Signature`
objects, not a scalar.

The migration playbook proceeds in three phases.

### Phase A — Trigger criteria (the "when")

A trigger event is any one of:

1. NIST publishes a PQ-cryptanalytic advisory affecting Ed25519 (or any
   other v1.0 algorithm) at a severity >= "deprecate immediately."
2. A peer-reviewed advance reduces the classical security margin of
   Ed25519 to <100 bits.
3. The HereForEver board (or, post-hand-off, the steward governance
   body) determines, in its own assessment, that the precautionary
   threshold has been crossed regardless of (1) and (2).

Any of (1), (2), (3) is sufficient. The board / steward determination
in (3) is the safety valve and intentionally subjective.

### Phase B — Hybrid signing (the "how to start")

When a trigger fires:

1. Add the chosen PQ algorithm (recommended: `ml-dsa-65` per NIST FIPS
   204; final selection MUST land as a successor ADR before deployment)
   to the registered `alg` set in `SPEC.md` §7.
2. **New writes** append a hybrid signature: the existing Ed25519
   signature is preserved; a second `Signature` object with the new
   `alg` is appended to the `signatures` array. Both must verify for
   the envelope to be considered current.
3. Spec `MINOR` bumps; reader behavior:
   - Readers running the new spec verify both signatures.
   - Readers running the old spec verify Ed25519 and log the unknown
     `alg`. Per §7.3 they MUST NOT reject on an unknown `alg`.

### Phase C — Re-signing existing archives (the "back-fill")

Existing archives written before the trigger contain only Ed25519
signatures. They remain valid under §7.3 (their Ed25519 signatures still
verify). Re-signing them is permitted but not required.

If re-signing is performed:

1. The re-signing operation appends a new `Signature` object to the
   envelope's `signatures` array. The envelope body is **not modified**.
2. Re-signing requires custody of the original consent-signing key OR
   custody of an explicitly-attested replacement key. Replacement keys
   are introduced via a separate "consent-key rotation" ADR (not yet
   filed; will be needed before any large-scale re-sign campaign).
3. Re-signed envelopes' Merkle leaves change (the file content
   changed); `manifest.json.merkle_root` MUST be recomputed.

### Reader behaviour for mixed-primitive archives

A reader encountering an archive whose envelopes carry a mix of `alg`
values:

- MUST verify every `alg` it knows.
- MAY skip — but MUST log — `alg` values it does not.
- MUST NOT reject the envelope solely because some signatures are
  unverifiable due to unknown `alg`.

This rule is what makes Phase B in-MAJOR: an old reader keeps working
on a new archive.

### Cryptoshred audit-log entries

The same `Signature` array applies to cryptoshred audit-log entries.
The attestation signing key transitions in lockstep with the consent
key transition; the rotation ADR will cover both.

## Alternatives considered

- **Ship hybrid at v1.0.** Rejected — ML-DSA implementations are still
  maturing in early 2026, and performance/size costs are non-trivial.
  Adopting hybrid before the threshold is real costs durability margin
  for no gain.
- **Major-version bump on the migration.** Rejected — would break every
  v1.0 reader at exactly the moment families need their archives to
  keep working without disruption. The array design avoids this.
- **External signing service.** Rejected — couples archive verification
  to a network service. Counter to the offline-rebuildable promise.

## Consequences

Intended:
- Post-quantum migration is a writer-side and tooling change, not a
  schema-MAJOR change.
- Existing archives remain readable through the migration. Old readers
  keep working.

Accepted:
- The `signatures` array adds a small amount of v1.0 schema complexity
  vs. a scalar. We accept that as durability insurance.
- Phase C re-signing depends on key custody — if a subject's
  consent-signing key is destroyed (e.g., as part of cryptoshredding),
  the envelope cannot be re-signed. That is the correct behavior:
  cryptoshredded subjects don't need their consent envelopes re-signed
  because their corpora are no longer recoverable.

## References

- `SPEC.md` §5.4, §5.5, §7
- ADR-0002 (Ed25519 primitive choice)
- NIST FIPS 204 (ML-DSA); NIST FIPS 205 (SLH-DSA).
- Internal: HER-9 sign-off comment (2026-04-16) — door #5 amendment.
