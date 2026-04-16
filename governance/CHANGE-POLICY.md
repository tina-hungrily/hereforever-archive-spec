# Change Policy

This document is normative. It governs who may land changes against this
specification, how those changes are reviewed, what the deprecation window
looks like, and what happens when an approver becomes unavailable.

## 1. Scope

This policy applies to:

- `SPEC.md`
- `schema/**`
- `tools/**`
- `adapters/**`
- `evals/**`
- `governance/**`
- `decisions/**`

Changes to `examples/`, `README.md`, `CHANGELOG.md`, and `NOTICE` MAY be
landed under a lighter "documentation track" requiring a single approver,
provided they do not touch any normative file.

## 2. Approvers

### 2.1 v1.0 approver set

At the v1.0 tag, the approver set is:

| Seat                           | Holder                                  |
| ------------------------------ | --------------------------------------- |
| Engineering authority          | HereForEver CTO                         |
| Strategic / business authority | HereForEver CEO                         |

Both seats are **required** to approve any change in scope (§1).

Approvers identify themselves by GPG-signed commit. The set of accepted
signing keys is recorded in `governance/APPROVER-KEYS.md` (Phase 2 — seeded
as a placeholder pending board-approved key generation ceremony).

### 2.2 Phase 2 — steward seat

At the first steward hand-off (Phase 2), a third seat is added:

| Seat                           | Holder                                  |
| ------------------------------ | --------------------------------------- |
| Steward authority              | The named steward organization          |

After hand-off, **two of three** approvers are required to land a change.
The CTO and CEO seats remain in place during a transition period defined in
the hand-off attestation; per the steward succession policy, they wind down
when the hand-off attestation reaches its declared sunset date.

## 3. Successor rule (>30-day unavailability)

If a seated approver is unavailable for **more than 30 consecutive
calendar days** (no commits, no comment activity, no out-of-band response
to a quorum poll initiated by the other approver), the HereForEver board
MAY designate a replacement.

### 3.1 Quorum poll procedure

1. The remaining approver(s) post a public "quorum poll" issue in this
   repository naming the unavailable approver, the period of inactivity,
   and a reasonable response window (≥7 calendar days).
2. If the unavailable approver does not respond within the response window,
   the remaining approver(s) escalate to the HereForEver board (or, post-
   hand-off, to the steward governance body).
3. The board (or steward governance body) MAY:
   - Restore the original approver (if they can be reached).
   - Designate a replacement.
   - Wind down the seat (only permitted at or after Phase 2 transition
     sunset).

### 3.2 Successor attestation

A designated replacement assumes the seat by submitting a **successor
attestation** to `governance/SUCCESSORS.md`, containing:

- The seat being assumed.
- The replacement's identity and signing public key.
- A reference to the board (or steward governance body) authorization.
- A signature from the *outgoing* approver, OR — if the outgoing approver
  is genuinely unreachable — a signature from a board majority (or steward
  governance majority) that satisfies the board's standing rules.

The successor attestation is itself a normative change to this repository
and is subject to this policy. The first such successor in Phase 1 is
necessarily an unusual case: it requires a board majority signature
because there is no third approver. The board will publish its standing
rules for that signature in `governance/BOARD-RULES.md` (Phase 2 — seeded
placeholder).

### 3.3 Why this rule exists

A two-approver set that silently breaks on one absence is fragile over an
80-year horizon. People retire, change companies, become unreachable, or
die. The successor rule guarantees that an unavailable approver cannot
indefinitely block the spec's evolution, while preserving accountability:
every replacement is publicly attested and traceable.

## 4. Change review process

### 4.1 Pull-request flow

All changes (in scope per §1) land as pull requests against `main`.

A pull request requires:

1. A clear title and description naming the change and its motivation.
2. A new ADR (or update to an existing ADR) for any change that touches a
   normative section of `SPEC.md`, the `schema/` directory, or
   `governance/`.
3. Passing CI: schema-validate, the round-trip eval, the provider-swap
   eval, the cryptoshred dry-run eval, and the open-weights liveness eval
   (see `evals/`).
4. Approvals from the required approver set (§2).

### 4.2 Backwards-compatibility check

Pull requests that touch `SPEC.md` §3, §4, §5, §6, §7, or §10 MUST be
reviewed against the deprecation window in `SPEC.md` §2.4. The reviewing
approver MUST explicitly comment on whether the change:

- adds an optional field (in-MAJOR, no deprecation event), or
- deprecates a field (no removal yet — counter starts), or
- removes a field (must satisfy ≥25-yr writer-ban OR ≥50-yr reader-ban
  floor), or
- requires a `MAJOR` bump (forbidden unless a bidirectional transformer
  ships in the same tag).

A change that fails the backwards-compatibility check **MUST NOT** be
merged.

### 4.3 Bidirectional transformer requirement

Any change that breaks a `v1.0` archive — and there should be vanishingly
few of these — requires a tool that can losslessly transform a `v1.0`
archive forward into the new format **and** back. The transformer MUST
be checked into `tools/migrations/` and pass a CI eval that round-trips
the synthetic subject through the transformer in both directions with no
loss.

## 5. Deprecation window

Normatively defined in `SPEC.md` §2.4. Summarized here for cross-reference:

| Event                                            | Minimum lead time |
| ------------------------------------------------ | ----------------- |
| Marking a field deprecated (announce-only)       | 0 years           |
| Removing a deprecated field from new writes      | ≥ 25 years        |
| Hard-removing a field from the schema            | ≥ 50 years        |
| Major version bump that breaks `v1.0` archives   | NEVER unless a bidirectional transformer ships the same tag |

The 50-year reader-ban floor is calibrated to the 80-year endowment
horizon — readers running today must keep working until the endowment
itself winds down.

## 6. Emergency changes

There is no emergency-bypass mechanism for this policy. The 80-year
horizon is incompatible with "we'll fix the process later." If the
emergency is severe enough to warrant breaking this policy, it is severe
enough to warrant a board (or steward governance body) action — which
will land as an attested change under this policy, retrospectively.

A security advisory affecting reader/writer implementations does NOT
require breaking this policy: implementations live in `tools/`,
`adapters/`, and downstream products, all of which can be patched on a
normal pull-request cadence. The format itself is the artifact this
policy protects.

## 7. Amendment of this policy

This policy is itself within the scope defined in §1. Amendments require
the standard approver set under §2 and the standard review process under
§4. The successor rule in §3 cannot be removed by amendment without an
explicit board (or steward governance body) action attesting to the
removal — the same standard as a successor attestation.
