"""Eval runner — execution + judging + reporting.

Implements the four eval types declared in
``runner/manifests.py :: EvalType``:

- ``drop_vs_baseline`` (round-trip): rehydrate the archive, run twin-chat
  on every fidelity-suite prompt, judge each candidate against the
  reference, compare the mean to the baseline.
- ``delta_against_baselines`` (provider-swap): same as above but run
  with two adapter slots (``a``, ``b``) and assert |mean_a − mean_b|.
- ``cryptoshred_triggers``: for each trigger run cryptoshred with
  --dry-run against a fresh attestation keypair, then re-verify the
  printed entry's signature with the matching public key.
- ``liveness``: run twin-chat on a single prompt, assert non-empty
  output + verify-archive exits 0.

Exit codes match ``runner/README.md``:
    0 ok | 1 generic | 2 pass-criterion failed | 3 suite-hash drift | 4 unsupported
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .manifests import (
    EvalMode,
    Manifest,
    ManifestError,
    SUPPORTED_MAJOR,
    load_manifest,
)


EXIT_OK = 0
EXIT_GENERIC = 1
EXIT_PASS_FAILED = 2
EXIT_SUITE_DRIFT = 3
EXIT_UNSUPPORTED = 4


# -----------------------------------------------------------------------------
# Repo wiring — the runner is invoked as ``python evals/runner ...`` from
# the archive-spec/ root. We need ``tools/`` on sys.path so we can import
# _common.* and the per-tool core modules; we also expose adapters via
# ``_common.adapters.load_adapter``.
# -----------------------------------------------------------------------------


def _archive_spec_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent  # archive-spec/


def _ensure_tools_on_path() -> None:
    tools = _archive_spec_root() / "tools"
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))


def _load_tool_core(name: str) -> Any:
    """Load ``tools/<name>/core.py`` as a uniquely-named module.

    Mirrors the pattern in ``tools/tests/conftest.py``. We can't ``import
    core`` because each tool's core.py shares the module name.
    """
    _ensure_tools_on_path()
    path = _archive_spec_root() / "tools" / name / "core.py"
    spec = importlib.util.spec_from_file_location(
        f"archive_spec_tool_{name.replace('-', '_')}_core", path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# -----------------------------------------------------------------------------
# Result + reporting types.
# -----------------------------------------------------------------------------


@dataclass
class PromptScore:
    prompt_id: str
    score: float
    candidate_preview: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "prompt_id": self.prompt_id,
            "score": round(float(self.score), 6),
            "candidate_preview": self.candidate_preview[:160],
        }


@dataclass
class Result:
    eval_name: str
    eval_type: str
    mode: EvalMode
    ok: bool
    exit_code: int
    summary: str
    started_at: str
    finished_at: str
    details: dict[str, Any] = field(default_factory=dict)
    messages: list[str] = field(default_factory=list)
    fidelity_suite_sha256: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0",
            "eval_name": self.eval_name,
            "eval_type": self.eval_type,
            "mode": self.mode,
            "ok": self.ok,
            "exit_code": self.exit_code,
            "summary": self.summary,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "details": self.details,
            "messages": self.messages,
            "fidelity_suite_sha256": self.fidelity_suite_sha256,
        }


def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# -----------------------------------------------------------------------------
# Fidelity-suite + baseline helpers.
# -----------------------------------------------------------------------------


def load_fidelity_suite(repo_root: Path, manifest: Manifest) -> tuple[dict, str]:
    if manifest.fidelity_suite is None:
        raise ManifestError(f"{manifest.name}: no fidelity_suite configured")
    path = (repo_root / manifest.fidelity_suite).resolve()
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    suite = json.loads(raw.decode("utf-8"))
    if not isinstance(suite, dict) or "prompts" not in suite:
        raise ManifestError(f"{path}: malformed fidelity suite")
    return suite, sha


def load_reference_text(archive_root: Path, response_id: str) -> str | None:
    transcripts = archive_root / "transcripts" / "responses.jsonl"
    if not transcripts.exists():
        return None
    for line in transcripts.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("id") == response_id:
            return row.get("transcript")
    return None


def load_baseline(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_baseline(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# -----------------------------------------------------------------------------
# twin-chat invocation against a freshly-rehydrated corpus.
# -----------------------------------------------------------------------------


@dataclass
class TwinSetup:
    corpus_dir: Path
    archive_root: Path
    cleanup: list[Path]


def rehydrate_into_tmp(archive_root: Path) -> TwinSetup:
    rehydrate = _load_tool_core("rehydrate-corpus")
    target = Path(tempfile.mkdtemp(prefix="evals-rehydrate-"))
    report = rehydrate.rehydrate(
        archive_root=archive_root,
        target=target,
    )
    if not report.ok:
        for m in report.messages:
            print(f"rehydrate: {m}", file=sys.stderr)
        raise RuntimeError(f"rehydrate-corpus failed: exit={report.exit_code}")
    # twin-chat looks for persona.json under the corpus dir, but
    # rehydrate-corpus only writes corpus.db + objects/. Copy persona
    # over so TwinSession.open succeeds. We do this in the runner (not
    # in rehydrate-corpus) because the SPEC §4 layout intentionally
    # keeps persona at the archive root, and stewards may rehydrate
    # against alternate persona files at runtime.
    persona_src = archive_root / "persona.json"
    if persona_src.exists():
        shutil.copy2(persona_src, target / "persona.json")
    return TwinSetup(corpus_dir=target, archive_root=archive_root, cleanup=[target])


def cleanup_setup(setup: TwinSetup) -> None:
    for p in setup.cleanup:
        shutil.rmtree(p, ignore_errors=True)


def open_twin_session(corpus_dir: Path, adapter_name: str):
    twin_chat = _load_tool_core("twin-chat")
    return twin_chat.TwinSession.open(corpus_dir=corpus_dir, adapter_name=adapter_name)


# -----------------------------------------------------------------------------
# Judging — uses the configured judge adapter.
# -----------------------------------------------------------------------------


def _load_judge_adapter(adapter_name: str):
    _ensure_tools_on_path()
    from _common import adapters as _adapters  # type: ignore[import-not-found]

    return _adapters.load_adapter(adapter_name).adapter


def judge_one(judge_adapter, *, rubric: str, candidate: str, reference: str) -> float:
    res = judge_adapter.judge(rubric=rubric, candidate=candidate, reference=reference)
    score = float(res.score)
    if score < 0.0:
        score = 0.0
    if score > 1.0:
        score = 1.0
    return score


# -----------------------------------------------------------------------------
# Per-eval-type runners.
# -----------------------------------------------------------------------------


def run_drop_vs_baseline(
    repo_root: Path, manifest: Manifest, *, regen: bool
) -> Result:
    started = _now_iso()
    suite, suite_sha = load_fidelity_suite(repo_root, manifest)
    archive_root = (repo_root / manifest.artifacts["archive"]).resolve()

    setup = rehydrate_into_tmp(archive_root)
    try:
        complete_adapter_name = manifest.adapter_for("complete")
        judge_adapter_name = manifest.adapter_for("judge")
        session = open_twin_session(setup.corpus_dir, complete_adapter_name)
        judge_adapter = _load_judge_adapter(judge_adapter_name)
        scores = _score_suite(session, judge_adapter, archive_root, suite)
    finally:
        cleanup_setup(setup)

    mean = _mean_score(scores)
    if regen:
        return _emit_regen_baseline(
            manifest=manifest, mode=manifest.mode, suite_sha=suite_sha,
            scores=scores, mean=mean, started=started,
        )

    baseline_path = manifest.baseline_path(repo_root)
    baseline = load_baseline(baseline_path)
    drift = _check_suite_drift(suite_sha, baseline, started, manifest)
    if drift is not None:
        return drift

    drop = max(0.0, float(baseline.get("mean_score", 0.0)) - mean)
    max_drop = float(manifest.pass_criterion["max_drop"])
    ok = drop <= max_drop
    summary = (
        f"round-trip {manifest.mode}: mean={mean:.4f} "
        f"baseline={baseline.get('mean_score', 0.0):.4f} drop={drop:.4f} "
        f"max_drop={max_drop:.4f} → {'PASS' if ok else 'FAIL'}"
    )
    return Result(
        eval_name=manifest.name, eval_type=manifest.type, mode=manifest.mode,
        ok=ok, exit_code=EXIT_OK if ok else EXIT_PASS_FAILED,
        summary=summary, started_at=started, finished_at=_now_iso(),
        details={
            "mean_score": round(mean, 6),
            "baseline_mean": round(float(baseline.get("mean_score", 0.0)), 6),
            "drop": round(drop, 6),
            "max_drop": max_drop,
            "scores": [s.to_json() for s in scores],
            "complete_adapter": complete_adapter_name,
            "judge_adapter": judge_adapter_name,
        },
        fidelity_suite_sha256=suite_sha,
    )


def run_delta_against_baselines(
    repo_root: Path, manifest: Manifest, *, regen: bool
) -> Result:
    started = _now_iso()
    suite, suite_sha = load_fidelity_suite(repo_root, manifest)
    archive_root = (repo_root / manifest.artifacts["archive"]).resolve()

    setup = rehydrate_into_tmp(archive_root)
    try:
        a_name = manifest.adapter_for("a")
        b_name = manifest.adapter_for("b")
        judge_name = manifest.adapter_for("judge")

        sess_a = open_twin_session(setup.corpus_dir, a_name)
        sess_b = open_twin_session(setup.corpus_dir, b_name)
        judge_adapter = _load_judge_adapter(judge_name)

        scores_a = _score_suite(sess_a, judge_adapter, archive_root, suite)
        scores_b = _score_suite(sess_b, judge_adapter, archive_root, suite)
    finally:
        cleanup_setup(setup)

    mean_a = _mean_score(scores_a)
    mean_b = _mean_score(scores_b)
    delta = abs(mean_a - mean_b)

    if regen:
        return _emit_regen_delta_baseline(
            manifest=manifest, mode=manifest.mode, suite_sha=suite_sha,
            scores_a=scores_a, scores_b=scores_b,
            mean_a=mean_a, mean_b=mean_b, delta=delta, started=started,
        )

    baseline_path = manifest.baseline_path(repo_root)
    baseline = load_baseline(baseline_path)
    drift = _check_suite_drift(suite_sha, baseline, started, manifest)
    if drift is not None:
        return drift

    max_delta = float(manifest.pass_criterion["max_delta"])
    ok = delta <= max_delta
    summary = (
        f"provider-swap {manifest.mode}: a={mean_a:.4f} b={mean_b:.4f} "
        f"delta={delta:.4f} max_delta={max_delta:.4f} → {'PASS' if ok else 'FAIL'}"
    )
    return Result(
        eval_name=manifest.name, eval_type=manifest.type, mode=manifest.mode,
        ok=ok, exit_code=EXIT_OK if ok else EXIT_PASS_FAILED,
        summary=summary, started_at=started, finished_at=_now_iso(),
        details={
            "mean_a": round(mean_a, 6),
            "mean_b": round(mean_b, 6),
            "delta": round(delta, 6),
            "max_delta": max_delta,
            "scores_a": [s.to_json() for s in scores_a],
            "scores_b": [s.to_json() for s in scores_b],
            "adapter_a": a_name,
            "adapter_b": b_name,
            "judge_adapter": judge_name,
        },
        fidelity_suite_sha256=suite_sha,
    )


def run_cryptoshred_triggers(
    repo_root: Path, manifest: Manifest, *, regen: bool
) -> Result:
    started = _now_iso()
    archive_root = (repo_root / manifest.artifacts["archive"]).resolve()

    cryptoshred = _load_tool_core("cryptoshred")
    _ensure_tools_on_path()
    from _common import signatures as _sigs  # type: ignore[import-not-found]

    triggers = list(manifest.triggers or [])
    per_trigger: list[dict[str, Any]] = []
    failures: list[str] = []

    tmp = Path(tempfile.mkdtemp(prefix="evals-cryptoshred-"))
    try:
        kp = _sigs.KeyPair.generate()
        priv_path = tmp / "attestation-priv.pem"
        pub_path = tmp / "attestation-pub.pem"
        priv_path.write_bytes(_sigs.private_key_to_pem(kp.private))
        pub_path.write_bytes(_sigs.public_key_to_pem(kp.public))
        attest_fp = _sigs.public_key_fingerprint(kp.public)

        for trigger in triggers:
            report = cryptoshred.run_shred(
                archive_root,
                trigger=trigger,
                dry_run=True,
                signing_key_pem=priv_path,
            )
            if not report.ok or report.entry is None:
                failures.append(f"{trigger}: dry-run report not ok ({report.exit_code})")
                continue
            entry = report.entry
            sigs = entry.get("signatures", [])
            if not sigs:
                failures.append(f"{trigger}: dry-run entry has no signatures")
                continue

            pub = _sigs.load_public_key_pem(pub_path)
            key_by_fp = {attest_fp: pub}
            verified = False
            for s in sigs:
                res = _sigs.verify_signature(entry, s, key_by_fingerprint=key_by_fp)
                if res.kind == "ok":
                    verified = True
                    break
            if not verified:
                failures.append(f"{trigger}: signature did not verify")
                continue

            if entry.get("schema_version") != cryptoshred.AUDIT_SCHEMA_VERSION:
                failures.append(
                    f"{trigger}: audit schema_version {entry.get('schema_version')!r} "
                    f"!= expected {cryptoshred.AUDIT_SCHEMA_VERSION!r}"
                )
                continue
            if entry.get("trigger_path") != trigger:
                failures.append(
                    f"{trigger}: audit trigger_path {entry.get('trigger_path')!r} "
                    f"!= expected {trigger!r}"
                )
                continue
            if not entry.get("key_fingerprints"):
                failures.append(f"{trigger}: audit key_fingerprints empty")
                continue

            per_trigger.append(
                {
                    "trigger": trigger,
                    "verified": True,
                    "event_id": entry.get("event_id"),
                    "key_fingerprints": entry.get("key_fingerprints"),
                }
            )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok = not failures and len(per_trigger) == len(triggers)
    summary = (
        f"cryptoshred-dry-run {manifest.mode}: {len(per_trigger)}/{len(triggers)} "
        f"triggers verified → {'PASS' if ok else 'FAIL'}"
    )
    return Result(
        eval_name=manifest.name, eval_type=manifest.type, mode=manifest.mode,
        ok=ok, exit_code=EXIT_OK if ok else EXIT_PASS_FAILED,
        summary=summary, started_at=started, finished_at=_now_iso(),
        details={
            "per_trigger": per_trigger,
            "failures": failures,
            "expected_triggers": triggers,
        },
        messages=failures,
    )


def run_liveness(
    repo_root: Path, manifest: Manifest, *, regen: bool
) -> Result:
    started = _now_iso()
    suite, suite_sha = load_fidelity_suite(repo_root, manifest)
    archive_root = (repo_root / manifest.artifacts["archive"]).resolve()

    pc = manifest.pass_criterion
    require_nonempty = bool(pc.get("require_nonempty", True))
    require_manifest_verify = bool(pc.get("require_manifest_verify", True))

    failures: list[str] = []
    text = ""
    verify_exit = -1

    if require_manifest_verify:
        verify = _load_tool_core("verify-archive")
        report = verify.verify(archive_root)
        verify_exit = report.exit_code
        if report.exit_code != verify.EXIT_OK:
            failures.append(
                f"verify-archive exit={report.exit_code}: "
                + "; ".join(report.messages[-3:])
            )

    setup = rehydrate_into_tmp(archive_root)
    try:
        liveness_adapter = manifest.adapter_for("liveness")
        session = open_twin_session(setup.corpus_dir, liveness_adapter)
        prompts = suite.get("prompts", [])
        if not prompts:
            failures.append("fidelity suite has no prompts")
        else:
            text = session.respond(prompts[0]["user_prompt"]).strip()
            if require_nonempty and not text:
                failures.append("liveness response is empty")
    finally:
        cleanup_setup(setup)

    ok = not failures
    summary = (
        f"open-weights-liveness {manifest.mode}: nonempty={bool(text)} "
        f"verify_exit={verify_exit} → {'PASS' if ok else 'FAIL'}"
    )
    return Result(
        eval_name=manifest.name, eval_type=manifest.type, mode=manifest.mode,
        ok=ok, exit_code=EXIT_OK if ok else EXIT_PASS_FAILED,
        summary=summary, started_at=started, finished_at=_now_iso(),
        details={
            "candidate_preview": text[:200],
            "verify_archive_exit": verify_exit,
            "require_nonempty": require_nonempty,
            "require_manifest_verify": require_manifest_verify,
            "liveness_adapter": manifest.adapter_for("liveness"),
        },
        messages=failures,
        fidelity_suite_sha256=suite_sha,
    )


# -----------------------------------------------------------------------------
# Helpers shared across eval types.
# -----------------------------------------------------------------------------


def _score_suite(session, judge_adapter, archive_root: Path, suite: dict) -> list[PromptScore]:
    out: list[PromptScore] = []
    for prompt in suite.get("prompts", []):
        candidate = session.respond(prompt["user_prompt"]).strip()
        reference = load_reference_text(archive_root, prompt["reference_response_id"]) or ""
        score = judge_one(
            judge_adapter,
            rubric=prompt["rubric"],
            candidate=candidate,
            reference=reference,
        )
        out.append(
            PromptScore(
                prompt_id=prompt["id"],
                score=score,
                candidate_preview=candidate,
            )
        )
    return out


def _mean_score(scores: list[PromptScore]) -> float:
    if not scores:
        return 0.0
    return sum(s.score for s in scores) / len(scores)


def _check_suite_drift(
    suite_sha: str, baseline: dict, started: str, manifest: Manifest
) -> Result | None:
    expected = baseline.get("fidelity_suite_sha256")
    if expected and expected != suite_sha:
        return Result(
            eval_name=manifest.name, eval_type=manifest.type, mode=manifest.mode,
            ok=False, exit_code=EXIT_SUITE_DRIFT,
            summary=(
                f"{manifest.name}: fidelity-suite sha256 drift "
                f"(baseline={expected[:12]}…, on-disk={suite_sha[:12]}…). "
                f"Re-run with --regen after PR review."
            ),
            started_at=started, finished_at=_now_iso(),
            details={
                "baseline_sha256": expected,
                "on_disk_sha256": suite_sha,
            },
        )
    return None


def _emit_regen_baseline(
    *,
    manifest: Manifest,
    mode: EvalMode,
    suite_sha: str,
    scores: list[PromptScore],
    mean: float,
    started: str,
) -> Result:
    payload = {
        "schema_version": "1.0.0",
        "name": f"{manifest.name}.{mode}",
        "fidelity_suite_sha256": suite_sha,
        "mode": mode,
        "scores": [s.to_json() for s in scores],
        "mean_score": round(mean, 6),
    }
    return Result(
        eval_name=manifest.name, eval_type=manifest.type, mode=mode,
        ok=True, exit_code=EXIT_OK,
        summary=f"{manifest.name}: regenerated baseline (mode={mode})",
        started_at=started, finished_at=_now_iso(),
        details={"baseline_payload": payload},
        fidelity_suite_sha256=suite_sha,
    )


def _emit_regen_delta_baseline(
    *,
    manifest: Manifest,
    mode: EvalMode,
    suite_sha: str,
    scores_a: list[PromptScore],
    scores_b: list[PromptScore],
    mean_a: float,
    mean_b: float,
    delta: float,
    started: str,
) -> Result:
    payload = {
        "schema_version": "1.0.0",
        "name": f"{manifest.name}.{mode}",
        "fidelity_suite_sha256": suite_sha,
        "mode": mode,
        "scores_a": [s.to_json() for s in scores_a],
        "scores_b": [s.to_json() for s in scores_b],
        "mean_a": round(mean_a, 6),
        "mean_b": round(mean_b, 6),
        "delta": round(delta, 6),
    }
    return Result(
        eval_name=manifest.name, eval_type=manifest.type, mode=mode,
        ok=True, exit_code=EXIT_OK,
        summary=f"{manifest.name}: regenerated baseline (mode={mode})",
        started_at=started, finished_at=_now_iso(),
        details={"baseline_payload": payload},
        fidelity_suite_sha256=suite_sha,
    )


# -----------------------------------------------------------------------------
# Dispatcher + CLI.
# -----------------------------------------------------------------------------


_EVAL_FNS = {
    "drop_vs_baseline": run_drop_vs_baseline,
    "delta_against_baselines": run_delta_against_baselines,
    "cryptoshred_triggers": run_cryptoshred_triggers,
    "liveness": run_liveness,
}


def run(manifest: Manifest, *, repo_root: Path, regen: bool = False) -> Result:
    fn = _EVAL_FNS.get(manifest.type)
    if fn is None:
        raise ManifestError(f"unsupported eval type {manifest.type!r}")
    return fn(repo_root, manifest, regen=regen)


def write_result(result: Result, *, results_dir: Path) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    name = result.eval_name.replace("/", "_")
    out_path = results_dir / f"{name}-{result.started_at.replace(':', '')}.json"
    out_path.write_text(
        json.dumps(result.to_json(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return out_path


def write_baseline_from_result(result: Result, *, baseline_path: Path) -> None:
    payload = result.details.get("baseline_payload")
    if payload is None:
        raise RuntimeError("regen result has no baseline_payload")
    write_baseline(baseline_path, payload)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="evals/runner",
        description="Run a HereForEver archive-format eval manifest (SPEC §10.3).",
    )
    parser.add_argument("manifest", type=Path, help="path to the manifest YAML")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="repo root for resolving artifact paths (default: archive-spec/)",
    )
    parser.add_argument(
        "--regen",
        action="store_true",
        help="regenerate the baseline for the current mode (PR-reviewed; not auto-run in CI)",
    )
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=None,
        help="where to write the JSON result (default: archive-spec/evals/results/)",
    )
    parser.add_argument(
        "--no-write-result",
        action="store_true",
        help="skip writing the result JSON to disk (CI uses default behaviour)",
    )
    args = parser.parse_args(argv)

    repo_root = (args.repo_root or _archive_spec_root()).resolve()
    manifest_path = args.manifest.resolve()

    try:
        manifest = load_manifest(manifest_path)
    except ManifestError as exc:
        print(f"runner: manifest error: {exc}", file=sys.stderr)
        return EXIT_UNSUPPORTED if "schema_version" in str(exc) else EXIT_GENERIC
    except OSError as exc:
        print(f"runner: cannot read manifest: {exc}", file=sys.stderr)
        return EXIT_GENERIC

    try:
        result = run(manifest, repo_root=repo_root, regen=args.regen)
    except ManifestError as exc:
        print(f"runner: {exc}", file=sys.stderr)
        return EXIT_GENERIC
    except (OSError, RuntimeError) as exc:
        print(f"runner: {manifest.name} crashed: {exc}", file=sys.stderr)
        return EXIT_GENERIC

    if args.regen:
        baseline_path = manifest.baseline_path(repo_root)
        write_baseline_from_result(result, baseline_path=baseline_path)
        print(f"runner: regenerated {baseline_path}", file=sys.stdout)
        return EXIT_OK

    if not args.no_write_result:
        results_dir = args.results_dir or (repo_root / "evals" / "results")
        out_path = write_result(result, results_dir=results_dir)
        print(f"runner: wrote {out_path}", file=sys.stdout)

    print(result.summary, file=sys.stdout if result.ok else sys.stderr)
    for m in result.messages:
        print(f"  - {m}", file=sys.stderr)

    return result.exit_code
