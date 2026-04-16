# evals/runner

Small Python harness that executes the four [SPEC §10.3](../../SPEC.md)
eval manifests against the synthetic subject (or any conforming
archive) and emits a JSON result + exit code.

```
python evals/runner evals/round-trip.yaml
python evals/runner evals/provider-swap.yaml
python evals/runner evals/cryptoshred-dry-run.yaml
python evals/runner evals/open-weights-liveness.yaml
```

## Two-mode contract

The runner operates in one of two modes:

| Mode | Selected by | Adapters | Used in |
| ---- | ----------- | -------- | ------- |
| `stub` (default) | `HEREFOREVER_EVAL_MODE` unset or `=stub` | All adapter slots forced to `adapters/stub` | Every push CI; deterministic; no SaaS secrets |
| `normative` | `HEREFOREVER_EVAL_MODE=normative` | Manifest's `adapter.<slot>.normative` value (e.g. `anthropic`) | Release-gate workflow only; requires API keys / open-weights server |

This split exists so the public-repo CI can satisfy *all four evals
green on every push + baselines deterministic* without checking SaaS
API keys into a public repository. The `normative` mode is what the
spec normatively requires for the v1.0 release gate; it lands in a
follow-up release-gate workflow.

## Manifest schema

YAML, frozen at v1.0 — see `manifests.py :: MANIFEST_SCHEMA`. Every
manifest carries:

- `schema_version` — currently `"1.0.0"`.
- `name` — eval id; must match the file stem.
- `spec_section` — pointer back to `SPEC.md`.
- `type` — one of `drop_vs_baseline`, `delta_against_baselines`,
  `cryptoshred_triggers`, `liveness`.
- `adapter` — slot configuration. Each slot has `normative` (the
  spec-named adapter) and `ci_default` (what runs in stub mode).
- `artifacts.archive` — repo-relative path to the archive root.
- `pass_criterion` — type-specific (e.g. `max_drop`, `max_delta`).
- `fidelity_suite` — repo-relative path to the suite JSON. Optional
  for `cryptoshred_triggers` (the eval doesn't use the suite).
- `baseline` — map of mode ⇒ baseline JSON path. Required for the two
  baseline-comparing eval types.

## Pass-criterion math (frozen at v1.0)

- `mean = arithmetic mean of judge.score across every prompt in the
  fidelity suite`
- `drop = max(0, baseline.mean − eval.mean)`
- `delta = abs(adapter_a.mean − adapter_b.mean)`

The judge for each scoring eval is the configured `judge` adapter. In
stub mode, that's the deterministic stub judge (token-overlap with the
reference). In normative mode, that's the spec-named judge (e.g.
`anthropic` doing LLM-as-judge with the rubric).

## Baselines

`evals/baselines/<eval>.<mode>.json` — checked into the repo.

```json
{
  "schema_version": "1.0.0",
  "name": "round-trip.stub",
  "fidelity_suite_sha256": "<sha256 of fidelity-suite/v1.json bytes>",
  "mode": "stub",
  "scores": [{"prompt_id": "fp-childhood-home", "score": 0.42}, ...],
  "mean_score": 0.41
}
```

Regenerate with:

```
python evals/runner --regen evals/round-trip.yaml
```

`--regen` is PR-reviewed; CI never auto-regens. The `fidelity_suite_sha256`
field catches accidental drift in the suite — if the suite hash
changes without a baseline regen, CI fails.

## Results

Runner writes `evals/results/<eval>-<utc-isoformat>.json` for every
invocation. The `results/` directory is gitignored; CI uploads it as a
workflow artifact.

## Exit codes

- `0` — eval passed.
- `1` — generic error (I/O, manifest malformed, missing artifact).
- `2` — eval ran but failed its `pass_criterion`.
- `3` — fidelity-suite hash drift vs baseline (regen required).
- `4` — manifest schema version unsupported.

## Dependencies

- `pyyaml>=6,<7` (added to `tools/pyproject.toml`)
- `archive-spec-tools` (the `tools/` package)
- The four reference adapters under `adapters/` (used in normative mode;
  stub mode resolves the in-tree fallback if `adapters/stub/` is absent)
