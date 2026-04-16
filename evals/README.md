# Evals

Three normative evals that gate Phase 1 sign-off (plus one open-weights
liveness eval per ADR-0010). All run in CI on every push.

| Eval                              | Pass criterion                                     |
| --------------------------------- | -------------------------------------------------- |
| `round-trip.yaml`                 | ≤ 2% drop vs pre-archive baseline                  |
| `provider-swap.yaml`              | ≤ 5% delta on fidelity suite                       |
| `cryptoshred-dry-run.yaml`        | All three triggers (`family_revocation`, `legal_order`, `subject_authorized_in_life`) green |
| `open-weights-liveness.yaml`      | Non-empty output on synthetic subject; manifest verifies; **excluded** from the ≤ 5% bound |

**Status:** Phase 1 — eval YAML manifests + runner ship in a follow-up
commit alongside the tool implementations. The CI workflow stub
(`.github/workflows/ci.yml`) marks the eval job `continue-on-error:
true` until the runner exists; that flag is removed in the same commit
that lands the runner.
