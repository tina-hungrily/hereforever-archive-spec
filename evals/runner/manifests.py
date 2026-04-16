"""Eval manifest loader + schema validation (SPEC §10.3, frozen at v1.0).

Manifests are YAML files under ``archive-spec/evals/``. We hand-roll a
small validator rather than pulling jsonschema-yaml integration so the
runner stays dependency-light (``pyyaml`` only). The manifest schema
itself is documented in ``runner/README.md``.

Two-mode contract:
    HEREFOREVER_EVAL_MODE in {"stub", "normative"} (default "stub")

The mode picks which adapter the manifest's adapter slots resolve to.
Stub mode forces every slot to ``adapters/stub`` regardless of the
manifest's normative declaration; normative mode honors the manifest.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml


SUPPORTED_MAJOR = 1

EvalType = Literal[
    "drop_vs_baseline",
    "delta_against_baselines",
    "cryptoshred_triggers",
    "liveness",
]

EvalMode = Literal["stub", "normative"]


class ManifestError(ValueError):
    """Raised on malformed or unsupported eval manifests."""


@dataclass(frozen=True)
class AdapterSlot:
    """One adapter slot in the manifest (e.g. ``complete``, ``judge``, ``a``)."""

    normative: str
    ci_default: str

    def resolved(self, mode: EvalMode) -> str:
        return self.normative if mode == "normative" else self.ci_default


@dataclass
class Manifest:
    schema_version: str
    name: str
    spec_section: str
    type: EvalType
    artifacts: dict[str, Any]
    adapter: dict[str, AdapterSlot]
    pass_criterion: dict[str, Any]
    fidelity_suite: str | None = None
    baseline: dict[str, str] = field(default_factory=dict)
    triggers: list[str] | None = None
    description: str = ""
    source_path: Path | None = None

    @property
    def mode(self) -> EvalMode:
        env = os.environ.get("HEREFOREVER_EVAL_MODE", "stub").strip().lower()
        if env not in {"stub", "normative"}:
            raise ManifestError(
                f"HEREFOREVER_EVAL_MODE must be 'stub' or 'normative', got {env!r}"
            )
        return env  # type: ignore[return-value]

    def adapter_for(self, slot: str) -> str:
        if slot not in self.adapter:
            raise ManifestError(f"manifest {self.name!r} has no adapter slot {slot!r}")
        return self.adapter[slot].resolved(self.mode)

    def baseline_path(self, repo_root: Path) -> Path:
        rel = self.baseline.get(self.mode)
        if not rel:
            raise ManifestError(
                f"manifest {self.name!r} has no baseline for mode={self.mode!r}"
            )
        return (repo_root / rel).resolve()


def load_manifest(path: Path) -> Manifest:
    """Parse + validate ``path`` as an eval manifest."""
    raw_text = path.read_text(encoding="utf-8")
    try:
        raw = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ManifestError(f"manifest {path}: invalid YAML: {exc}") from exc

    if not isinstance(raw, dict):
        raise ManifestError(f"manifest {path}: top-level must be a mapping")

    schema_version = str(raw.get("schema_version", ""))
    try:
        major = int(schema_version.split(".", 1)[0])
    except (ValueError, AttributeError):
        raise ManifestError(
            f"manifest {path}: malformed schema_version {schema_version!r}"
        )
    if major > SUPPORTED_MAJOR:
        raise ManifestError(
            f"manifest {path}: schema_version {schema_version} > supported "
            f"MAJOR={SUPPORTED_MAJOR}; upgrade the runner."
        )

    name = raw.get("name")
    if not isinstance(name, str) or not name:
        raise ManifestError(f"manifest {path}: missing name")
    if path.stem != name:
        raise ManifestError(
            f"manifest {path}: name {name!r} must match file stem {path.stem!r}"
        )

    eval_type = raw.get("type")
    if eval_type not in {
        "drop_vs_baseline",
        "delta_against_baselines",
        "cryptoshred_triggers",
        "liveness",
    }:
        raise ManifestError(f"manifest {path}: bad type {eval_type!r}")

    spec_section = str(raw.get("spec_section", ""))
    if not spec_section:
        raise ManifestError(f"manifest {path}: missing spec_section")

    artifacts = raw.get("artifacts")
    if not isinstance(artifacts, dict) or "archive" not in artifacts:
        raise ManifestError(f"manifest {path}: artifacts.archive is required")

    pass_criterion = raw.get("pass_criterion")
    if not isinstance(pass_criterion, dict):
        raise ManifestError(f"manifest {path}: pass_criterion must be a mapping")
    _validate_pass_criterion(path, eval_type, pass_criterion)

    adapter_raw = raw.get("adapter")
    if not isinstance(adapter_raw, dict) or not adapter_raw:
        raise ManifestError(f"manifest {path}: adapter must be a non-empty mapping")
    adapter: dict[str, AdapterSlot] = {}
    for slot, val in adapter_raw.items():
        if not isinstance(val, dict):
            raise ManifestError(
                f"manifest {path}: adapter.{slot} must be a mapping with "
                f"normative + ci_default"
            )
        normative = val.get("normative")
        ci_default = val.get("ci_default")
        if not isinstance(normative, str) or not isinstance(ci_default, str):
            raise ManifestError(
                f"manifest {path}: adapter.{slot}.normative and ci_default "
                f"must be strings"
            )
        adapter[slot] = AdapterSlot(normative=normative, ci_default=ci_default)

    fidelity_suite = raw.get("fidelity_suite")
    if eval_type in {"drop_vs_baseline", "delta_against_baselines", "liveness"}:
        if not isinstance(fidelity_suite, str) or not fidelity_suite:
            raise ManifestError(
                f"manifest {path}: type={eval_type!r} requires fidelity_suite"
            )

    baseline_raw = raw.get("baseline", {})
    if eval_type in {"drop_vs_baseline", "delta_against_baselines"}:
        if not isinstance(baseline_raw, dict) or "stub" not in baseline_raw:
            raise ManifestError(
                f"manifest {path}: type={eval_type!r} requires baseline.stub"
            )
    baseline = {str(k): str(v) for k, v in (baseline_raw or {}).items()}

    triggers = raw.get("triggers")
    if eval_type == "cryptoshred_triggers":
        if not isinstance(triggers, list) or not triggers:
            raise ManifestError(
                f"manifest {path}: type=cryptoshred_triggers requires triggers list"
            )
        for t in triggers:
            if t not in {"family_revocation", "legal_order", "subject_authorized_in_life"}:
                raise ManifestError(
                    f"manifest {path}: unknown cryptoshred trigger {t!r}"
                )

    return Manifest(
        schema_version=schema_version,
        name=name,
        spec_section=spec_section,
        type=eval_type,  # type: ignore[arg-type]
        artifacts=artifacts,
        adapter=adapter,
        pass_criterion=pass_criterion,
        fidelity_suite=fidelity_suite,
        baseline=baseline,
        triggers=list(triggers) if triggers else None,
        description=str(raw.get("description", "")),
        source_path=path.resolve(),
    )


def _validate_pass_criterion(
    path: Path, eval_type: str, pass_criterion: dict[str, Any]
) -> None:
    if eval_type == "drop_vs_baseline":
        max_drop = pass_criterion.get("max_drop")
        if not isinstance(max_drop, (int, float)) or not (0.0 <= float(max_drop) <= 1.0):
            raise ManifestError(
                f"manifest {path}: pass_criterion.max_drop must be a float in [0,1]"
            )
    elif eval_type == "delta_against_baselines":
        max_delta = pass_criterion.get("max_delta")
        if not isinstance(max_delta, (int, float)) or not (0.0 <= float(max_delta) <= 1.0):
            raise ManifestError(
                f"manifest {path}: pass_criterion.max_delta must be a float in [0,1]"
            )
    elif eval_type == "cryptoshred_triggers":
        # No numeric criterion — pass = every trigger produces a verifiable
        # audit entry. Validated implicitly by the runner.
        pass
    elif eval_type == "liveness":
        for required in ("require_nonempty", "require_manifest_verify"):
            if not isinstance(pass_criterion.get(required), bool):
                raise ManifestError(
                    f"manifest {path}: pass_criterion.{required} must be bool"
                )
