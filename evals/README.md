# Evals

Four normative evals gate Phase 1 sign-off (per [SPEC §10.3](../SPEC.md#103-eval-bands)
and [ADR-0010](../decisions/0010-open-weights-adapter.md)). All four
run in CI on every push.

| Eval                              | Pass criterion                                                                              |
| --------------------------------- | ------------------------------------------------------------------------------------------- |
| `round-trip.yaml`                 | ≤ 2% drop vs pre-archive baseline                                                           |
| `provider-swap.yaml`              | ≤ 5% delta on fidelity suite                                                                |
| `cryptoshred-dry-run.yaml`        | All three triggers (`family_revocation`, `legal_order`, `subject_authorized_in_life`) green |
| `open-weights-liveness.yaml`      | Non-empty output on synthetic subject; manifest verifies; **excluded** from the ≤ 5% bound  |

## Two-mode contract (load-bearing)

The runner operates in one of two modes (`HEREFOREVER_EVAL_MODE`):

- **`stub` mode (default; every push CI):** every adapter slot — `complete`,
  `embed`, `judge`, `a`, `b`, `liveness`, `attestation` — is forced to
  `adapters/stub`. Stub is byte-deterministic, so the same commit
  produces the same scores. CI compares against the checked-in
  `evals/baselines/<eval>.stub.json` baselines.
- **`normative` mode (release-gate workflow only):** uses the
  spec-named adapters declared in each manifest (`anthropic`,
  `openai`, `ollama`). Requires `ANTHROPIC_API_KEY` /
  `OPENAI_API_KEY` / a reachable Ollama-class endpoint. Lands in a
  follow-up release-gate workflow; not run on every push.

This split is **the only mechanical way** to satisfy "all four evals
green on every push + baselines deterministic" for a public spec
repository that cannot hold SaaS API keys. A reader of CI green should
read it as: *the runner contract is honored, the format round-trips,
the cryptoshred audit format signs cleanly, and the open-weights
liveness path is structurally wired*. Frontier-fidelity scoring is the
release-gate workflow's job.

## Runner

```
python evals/runner evals/round-trip.yaml
python evals/runner evals/provider-swap.yaml
python evals/runner evals/cryptoshred-dry-run.yaml
python evals/runner evals/open-weights-liveness.yaml
```

See [`runner/README.md`](runner/README.md) for the full manifest schema,
exit codes, and baseline regeneration policy.

## Baselines

Checked into `evals/baselines/<eval>.<mode>.json`. Each baseline pins
the SHA-256 of the `fidelity-suite/v1.json` it was computed against;
CI fails fast (exit 3) if the suite drifts without a matching baseline
regen.

Regenerate (PR-reviewed; never auto-run in CI):

```
python evals/runner --regen evals/round-trip.yaml
```

## Fidelity suite

[`fidelity-suite/v1.json`](fidelity-suite/v1.json) is **frozen at
v1.0**. Six text-only prompts grounded one-to-one in the
synthetic-subject's six responses. Adding/removing a prompt is a
one-way door — requires an ADR and a baseline regen across every
mode.

## Results

Runner writes JSON results to `evals/results/`, which is gitignored.
CI uploads the directory as a workflow artifact for diagnostics.
