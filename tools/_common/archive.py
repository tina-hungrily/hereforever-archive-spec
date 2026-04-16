"""Archive reader + leaf enumerator.

SPEC §3 sets the directory layout and §6 sets the manifest integrity
model. This module is the single place where paths are enumerated and
manifest IO happens, so that every tool agrees on which files are
"archive leaves" (Merkle-covered) vs. ephemeral state.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator


MANIFEST_NAME = "manifest.json"
SUPPORTED_MAJOR = 1  # v1.x archives are supported by Phase 1 tools.


@dataclass(frozen=True)
class ArchivePaths:
    root: Path

    @property
    def manifest(self) -> Path:
        return self.root / MANIFEST_NAME

    @property
    def consent_envelopes(self) -> Path:
        return self.root / "consent" / "envelopes.jsonl"

    @property
    def consent_signatures_dir(self) -> Path:
        return self.root / "consent" / "signatures"

    @property
    def consent_pubkey_pem(self) -> Path:
        return self.root / "keys" / "consent-pubkey.pem"

    @property
    def cryptoshred_log(self) -> Path:
        return self.root / "cryptoshred-log.jsonl"

    @property
    def transcripts(self) -> Path:
        return self.root / "transcripts" / "responses.jsonl"

    @property
    def embeddings_dir(self) -> Path:
        return self.root / "embeddings"


def read_manifest(paths: ArchivePaths) -> dict:
    return json.loads(paths.manifest.read_text(encoding="utf-8"))


def write_manifest(paths: ArchivePaths, manifest: dict) -> None:
    # Pretty-printed, deterministic order per SPEC §3 spirit — though the
    # canonical Merkle input is the file bytes, so this just makes diffs
    # readable. We do NOT canonicalize manifest.json itself (it isn't
    # itself a leaf).
    paths.manifest.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def iter_leaf_files(paths: ArchivePaths) -> Iterator[Path]:
    """Yield every file that is a Merkle leaf — i.e. every file under the
    subject root except ``manifest.json`` itself. Order is not specified;
    callers that care must sort.

    SPEC §6.1: "For every file in the subject directory tree (excluding
    manifest.json itself)". We therefore include keys/, governance/,
    cryptoshred-log.jsonl, etc.

    We deliberately do NOT skip dotfiles: a writer that decides to stamp
    a ``.author`` file into the root MUST have it covered by the root
    hash.
    """
    root = paths.root.resolve()
    manifest = paths.manifest.resolve()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            p = Path(dirpath) / name
            rp = p.resolve()
            if rp == manifest:
                continue
            yield p


def relative_paths(paths: ArchivePaths, files: Iterable[Path]) -> list[tuple[Path, str]]:
    root = paths.root.resolve()
    out: list[tuple[Path, str]] = []
    for f in files:
        rp = f.resolve().relative_to(root)
        # Archive paths are always POSIX-style per SPEC §3.1.
        out.append((f, rp.as_posix()))
    return out


def load_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_no}: bad JSONL: {exc}") from exc
    return rows


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # JSONL writes are plain utf-8; the Merkle leaf will rehash after
    # write. We do NOT canonicalize rows — each row's signatures (if any)
    # committed to their own canonical payloads when signed, which is what
    # verify time re-checks.
    line = json.dumps(row, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
