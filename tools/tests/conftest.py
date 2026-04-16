"""Shared pytest fixtures for the archive-spec tools test suite.

We put ``tools/`` on ``sys.path`` so the tool ``core.py`` modules can
import ``_common.*`` the same way they would when invoked as
``python tools/<name>``. We then expose a ``synthetic_archive`` fixture
that stands up a fresh, verifiable archive in a tmp dir.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

_TOOLS = Path(__file__).resolve().parent.parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from _common import fixture as _fx  # noqa: E402
from _common import signatures as _sigs  # noqa: E402


def _load_tool_module(name: str, submodule: str = "core") -> Any:
    """Load ``tools/<name>/<submodule>.py`` as a fresh module.

    We can't just ``import core`` because each tool directory has its own
    ``core.py`` with the same module name. We use importlib with a unique
    name per tool.
    """
    path = _TOOLS / name / f"{submodule}.py"
    spec = importlib.util.spec_from_file_location(
        f"archive_spec_tool_{name.replace('-', '_')}_{submodule}", path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def synthetic_archive(tmp_path: Path):
    root = tmp_path / "archive"
    return _fx.build_archive(root)


@pytest.fixture
def synthetic_archive_mixed(tmp_path: Path):
    root = tmp_path / "archive-mixed"
    return _fx.build_archive(root, mixed_embeddings=True)


@pytest.fixture
def verify_archive_core():
    return _load_tool_module("verify-archive")


@pytest.fixture
def cryptoshred_core():
    return _load_tool_module("cryptoshred")


@pytest.fixture
def rehydrate_corpus_core():
    return _load_tool_module("rehydrate-corpus")


@pytest.fixture
def twin_chat_core():
    return _load_tool_module("twin-chat")


@pytest.fixture
def attestation_keypair_pem(tmp_path: Path):
    """Generate an attestation keypair; write both halves to tmp files.

    Returns ``(priv_pem_path, pub_pem_path, fingerprint_hex)``.
    """
    kp = _sigs.KeyPair.generate()
    priv_path = tmp_path / "attestation-priv.pem"
    pub_path = tmp_path / "attestation-pub.pem"
    priv_path.write_bytes(_sigs.private_key_to_pem(kp.private))
    pub_path.write_bytes(_sigs.public_key_to_pem(kp.public))
    fp = _sigs.public_key_fingerprint(kp.public)
    return priv_path, pub_path, fp
