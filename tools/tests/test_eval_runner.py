"""Eval-runner tests (HER-13, SPEC §10.3).

These tests cover the runner's contract:

- Manifest schema validation (per-type required fields, version pin).
- Two-mode adapter resolution (stub vs normative).
- Each of the four eval types end-to-end against a fresh synthetic
  archive built by ``_common.fixture``.
- Suite-hash drift detection (mutating fidelity_suite_sha256 in the
  baseline fails with EXIT_SUITE_DRIFT).

The runner package lives at ``archive-spec/evals/runner/`` and is not
on ``sys.path`` by default; we hoist ``evals/`` here so ``from runner
import ...`` resolves.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest


_ARCHIVE_SPEC = Path(__file__).resolve().parent.parent.parent  # archive-spec/
_EVALS = _ARCHIVE_SPEC / "evals"
if str(_EVALS) not in sys.path:
    sys.path.insert(0, str(_EVALS))

from runner import core as runner_core  # noqa: E402
from runner import manifests as runner_manifests  # noqa: E402


# ---------------------------------------------------------------------------
# Minimal in-process repo skeleton: copy the four manifests, the fidelity
# suite, and a freshly-built archive into a tmp dir so the runner has a
# real "repo root" to chew on. We intentionally do NOT rely on the
# checked-in synthetic-subject because that pulls HER-12 data; the
# fixture-built archive is enough for the runner's contract.
# ---------------------------------------------------------------------------


def _seed_repo(tmp_path: Path, synthetic_archive) -> Path:
    repo = tmp_path / "repo"
    (repo / "evals" / "fidelity-suite").mkdir(parents=True)
    (repo / "evals" / "baselines").mkdir(parents=True)
    (repo / "evals" / "results").mkdir(parents=True)
    (repo / "evals" / "runner").mkdir(parents=True)
    (repo / "tools").mkdir()
    (repo / "adapters").mkdir()

    # Copy archive into repo/examples/<name>/
    archive_target = repo / "examples" / "synthetic-fixture"
    shutil.copytree(synthetic_archive.root, archive_target)

    # Copy tools/ + adapters/ + evals/runner/ from the real repo so the
    # runner can resolve them from this synthesized root.
    shutil.copytree(_ARCHIVE_SPEC / "tools", repo / "tools", dirs_exist_ok=True)
    shutil.copytree(_ARCHIVE_SPEC / "adapters", repo / "adapters", dirs_exist_ok=True)
    shutil.copytree(_ARCHIVE_SPEC / "evals" / "runner", repo / "evals" / "runner", dirs_exist_ok=True)

    return repo


def _seed_fidelity_suite(repo: Path, synthetic_archive) -> Path:
    """Build a 2-prompt suite grounded in the fixture's first 2 responses."""
    transcripts = (synthetic_archive.root / "transcripts" / "responses.jsonl").read_text(
        encoding="utf-8"
    ).splitlines()
    rows = [json.loads(line) for line in transcripts if line.strip()][:2]
    suite = {
        "schema_version": "1.0.0",
        "name": "test-fidelity",
        "subject_archive": "examples/synthetic-fixture",
        "prompts": [
            {
                "id": f"fp-{i}",
                "user_prompt": f"Tell me about {row.get('prompt_id', 'this')}.",
                "reference_response_id": row["id"],
                "rubric": "Faithful to the reference response.",
            }
            for i, row in enumerate(rows)
        ],
    }
    suite_path = repo / "evals" / "fidelity-suite" / "v1.json"
    suite_path.write_text(json.dumps(suite, indent=2, sort_keys=True), encoding="utf-8")
    return suite_path


def _write_manifest(repo: Path, name: str, body: str) -> Path:
    p = repo / "evals" / f"{name}.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def _force_stub_mode(monkeypatch):
    monkeypatch.setenv("HEREFOREVER_EVAL_MODE", "stub")


# ---------------------------------------------------------------------------
# Manifest schema tests.
# ---------------------------------------------------------------------------


def test_manifest_load_round_trip(tmp_path):
    p = tmp_path / "round-trip.yaml"
    p.write_text(
        """
schema_version: "1.0.0"
name: round-trip
spec_section: "10.3"
type: drop_vs_baseline
artifacts:
  archive: examples/foo
adapter:
  complete:
    normative: anthropic
    ci_default: stub
  judge:
    normative: anthropic
    ci_default: stub
fidelity_suite: evals/fidelity-suite/v1.json
baseline:
  stub: evals/baselines/round-trip.stub.json
pass_criterion:
  max_drop: 0.02
""",
        encoding="utf-8",
    )
    m = runner_manifests.load_manifest(p)
    assert m.name == "round-trip"
    assert m.type == "drop_vs_baseline"
    assert m.adapter["complete"].normative == "anthropic"
    assert m.adapter["complete"].ci_default == "stub"


def test_manifest_name_must_match_filename(tmp_path):
    p = tmp_path / "wrong-name.yaml"
    p.write_text(
        """
schema_version: "1.0.0"
name: round-trip
spec_section: "10.3"
type: drop_vs_baseline
artifacts: {archive: examples/x}
adapter:
  complete: {normative: x, ci_default: stub}
  judge: {normative: x, ci_default: stub}
fidelity_suite: foo
baseline: {stub: bar}
pass_criterion: {max_drop: 0.02}
""",
        encoding="utf-8",
    )
    with pytest.raises(runner_manifests.ManifestError, match="must match file stem"):
        runner_manifests.load_manifest(p)


def test_manifest_rejects_unknown_eval_type(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text(
        """
schema_version: "1.0.0"
name: bad
spec_section: "10.3"
type: not-a-type
artifacts: {archive: x}
adapter: {complete: {normative: x, ci_default: stub}}
pass_criterion: {}
""",
        encoding="utf-8",
    )
    with pytest.raises(runner_manifests.ManifestError, match="bad type"):
        runner_manifests.load_manifest(p)


def test_manifest_rejects_unsupported_major_version(tmp_path):
    p = tmp_path / "future.yaml"
    p.write_text(
        """
schema_version: "9.0.0"
name: future
spec_section: "10.3"
type: drop_vs_baseline
artifacts: {archive: x}
adapter:
  complete: {normative: x, ci_default: stub}
  judge: {normative: x, ci_default: stub}
fidelity_suite: foo
baseline: {stub: bar}
pass_criterion: {max_drop: 0.02}
""",
        encoding="utf-8",
    )
    with pytest.raises(runner_manifests.ManifestError, match="schema_version"):
        runner_manifests.load_manifest(p)


def test_adapter_slot_resolves_per_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("HEREFOREVER_EVAL_MODE", raising=False)
    p = tmp_path / "round-trip.yaml"
    p.write_text(
        """
schema_version: "1.0.0"
name: round-trip
spec_section: "10.3"
type: drop_vs_baseline
artifacts: {archive: examples/x}
adapter:
  complete: {normative: anthropic, ci_default: stub}
  judge: {normative: anthropic, ci_default: stub}
fidelity_suite: foo
baseline: {stub: bar}
pass_criterion: {max_drop: 0.02}
""",
        encoding="utf-8",
    )
    m = runner_manifests.load_manifest(p)
    # Default (unset) → stub
    assert m.adapter_for("complete") == "stub"
    monkeypatch.setenv("HEREFOREVER_EVAL_MODE", "normative")
    assert m.adapter_for("complete") == "anthropic"
    monkeypatch.setenv("HEREFOREVER_EVAL_MODE", "stub")
    assert m.adapter_for("complete") == "stub"
    monkeypatch.setenv("HEREFOREVER_EVAL_MODE", "bogus")
    with pytest.raises(runner_manifests.ManifestError):
        m.adapter_for("complete")


# ---------------------------------------------------------------------------
# End-to-end runs (in stub mode, against a fixture-built archive).
# ---------------------------------------------------------------------------


def test_round_trip_passes_after_regen(tmp_path, monkeypatch, synthetic_archive):
    _force_stub_mode(monkeypatch)
    repo = _seed_repo(tmp_path, synthetic_archive)
    _seed_fidelity_suite(repo, synthetic_archive)
    manifest_path = _write_manifest(
        repo,
        "round-trip",
        """
schema_version: "1.0.0"
name: round-trip
spec_section: "10.3"
type: drop_vs_baseline
artifacts: {archive: examples/synthetic-fixture}
adapter:
  complete: {normative: anthropic, ci_default: stub}
  judge: {normative: anthropic, ci_default: stub}
fidelity_suite: evals/fidelity-suite/v1.json
baseline: {stub: evals/baselines/round-trip.stub.json}
pass_criterion: {max_drop: 0.02}
""",
    )
    m = runner_manifests.load_manifest(manifest_path)

    regen = runner_core.run(m, repo_root=repo, regen=True)
    assert regen.ok
    runner_core.write_baseline_from_result(
        regen, baseline_path=m.baseline_path(repo)
    )

    result = runner_core.run(m, repo_root=repo, regen=False)
    assert result.ok, result.summary
    assert result.exit_code == runner_core.EXIT_OK
    assert result.details["drop"] == 0.0


def test_provider_swap_passes_after_regen(tmp_path, monkeypatch, synthetic_archive):
    _force_stub_mode(monkeypatch)
    repo = _seed_repo(tmp_path, synthetic_archive)
    _seed_fidelity_suite(repo, synthetic_archive)
    manifest_path = _write_manifest(
        repo,
        "provider-swap",
        """
schema_version: "1.0.0"
name: provider-swap
spec_section: "10.3"
type: delta_against_baselines
artifacts: {archive: examples/synthetic-fixture}
adapter:
  a: {normative: anthropic, ci_default: stub}
  b: {normative: openai, ci_default: stub}
  judge: {normative: anthropic, ci_default: stub}
fidelity_suite: evals/fidelity-suite/v1.json
baseline: {stub: evals/baselines/provider-swap.stub.json}
pass_criterion: {max_delta: 0.05}
""",
    )
    m = runner_manifests.load_manifest(manifest_path)

    regen = runner_core.run(m, repo_root=repo, regen=True)
    assert regen.ok
    runner_core.write_baseline_from_result(
        regen, baseline_path=m.baseline_path(repo)
    )

    result = runner_core.run(m, repo_root=repo, regen=False)
    assert result.ok, result.summary
    # Stub vs stub on identical retrieval → identical scores → delta = 0.
    assert result.details["delta"] == 0.0


def test_cryptoshred_dry_run_three_triggers(tmp_path, monkeypatch, synthetic_archive):
    _force_stub_mode(monkeypatch)
    repo = _seed_repo(tmp_path, synthetic_archive)
    manifest_path = _write_manifest(
        repo,
        "cryptoshred-dry-run",
        """
schema_version: "1.0.0"
name: cryptoshred-dry-run
spec_section: "10.3"
type: cryptoshred_triggers
artifacts: {archive: examples/synthetic-fixture}
adapter:
  attestation: {normative: stub, ci_default: stub}
triggers:
  - family_revocation
  - legal_order
  - subject_authorized_in_life
pass_criterion: {}
""",
    )
    m = runner_manifests.load_manifest(manifest_path)
    result = runner_core.run(m, repo_root=repo)
    assert result.ok, result.summary
    assert len(result.details["per_trigger"]) == 3
    triggers = {t["trigger"] for t in result.details["per_trigger"]}
    assert triggers == {
        "family_revocation",
        "legal_order",
        "subject_authorized_in_life",
    }


def test_open_weights_liveness_in_stub_mode(tmp_path, monkeypatch, synthetic_archive):
    _force_stub_mode(monkeypatch)
    repo = _seed_repo(tmp_path, synthetic_archive)
    _seed_fidelity_suite(repo, synthetic_archive)
    manifest_path = _write_manifest(
        repo,
        "open-weights-liveness",
        """
schema_version: "1.0.0"
name: open-weights-liveness
spec_section: "10.3"
type: liveness
artifacts: {archive: examples/synthetic-fixture}
adapter:
  liveness: {normative: ollama, ci_default: stub}
fidelity_suite: evals/fidelity-suite/v1.json
pass_criterion:
  require_nonempty: true
  require_manifest_verify: true
""",
    )
    m = runner_manifests.load_manifest(manifest_path)
    result = runner_core.run(m, repo_root=repo)
    assert result.ok, result.summary
    assert result.details["candidate_preview"]
    assert result.details["verify_archive_exit"] == 0


def test_suite_hash_drift_fails_with_exit_3(tmp_path, monkeypatch, synthetic_archive):
    _force_stub_mode(monkeypatch)
    repo = _seed_repo(tmp_path, synthetic_archive)
    suite_path = _seed_fidelity_suite(repo, synthetic_archive)
    manifest_path = _write_manifest(
        repo,
        "round-trip",
        """
schema_version: "1.0.0"
name: round-trip
spec_section: "10.3"
type: drop_vs_baseline
artifacts: {archive: examples/synthetic-fixture}
adapter:
  complete: {normative: anthropic, ci_default: stub}
  judge: {normative: anthropic, ci_default: stub}
fidelity_suite: evals/fidelity-suite/v1.json
baseline: {stub: evals/baselines/round-trip.stub.json}
pass_criterion: {max_drop: 0.02}
""",
    )
    m = runner_manifests.load_manifest(manifest_path)
    regen = runner_core.run(m, repo_root=repo, regen=True)
    runner_core.write_baseline_from_result(
        regen, baseline_path=m.baseline_path(repo)
    )

    # Mutate the suite — append a new prompt — without regenerating.
    suite = json.loads(suite_path.read_text(encoding="utf-8"))
    suite["prompts"].append(
        {
            "id": "fp-extra",
            "user_prompt": "Anything else?",
            "reference_response_id": suite["prompts"][0]["reference_response_id"],
            "rubric": "Faithful.",
        }
    )
    suite_path.write_text(json.dumps(suite, indent=2, sort_keys=True), encoding="utf-8")

    result = runner_core.run(m, repo_root=repo, regen=False)
    assert not result.ok
    assert result.exit_code == runner_core.EXIT_SUITE_DRIFT
    assert "drift" in result.summary.lower()


# ---------------------------------------------------------------------------
# Real-manifest sanity: the four shipped manifests parse + name-match.
# This makes the test suite catch any future YAML drift in the actual
# manifests in the repo (independent of an end-to-end run).
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "round-trip",
        "provider-swap",
        "cryptoshred-dry-run",
        "open-weights-liveness",
    ],
)
def test_shipped_manifest_parses(name):
    path = _ARCHIVE_SPEC / "evals" / f"{name}.yaml"
    m = runner_manifests.load_manifest(path)
    assert m.name == name
    assert m.spec_section == "10.3"
