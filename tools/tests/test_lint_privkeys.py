"""Tests for ``tools/lint-privkeys`` (HER-15).

These tests are a secondary safety net — the primary gate is the named
``privkey-allowlist`` CI job that runs the CLI directly. Keeping both
ensures a key-material leak cannot hide if a job is accidentally
removed from the workflow, and vice-versa.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest


# --------------------------------------------------------------------------- #
# Module loader (mirrors conftest.py's directory-script loader)               #
# --------------------------------------------------------------------------- #

_TOOLS = Path(__file__).resolve().parent.parent


def _load_lint_privkeys_core() -> Any:
    path = _TOOLS / "lint-privkeys" / "core.py"
    spec = importlib.util.spec_from_file_location(
        "archive_spec_tool_lint_privkeys_core", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def core() -> Any:
    return _load_lint_privkeys_core()


# --------------------------------------------------------------------------- #
# Constants used by the tests                                                 #
# --------------------------------------------------------------------------- #

REPO_ROOT = _TOOLS.parent
SYNTHETIC_PRIVKEY_REL = "examples/synthetic-subject/keys/consent-privkey.pem"

PKCS8_PREAMBLE = (
    b"-----BEGIN PRIVATE KEY-----\n"
    b"MC4CAQAwBQYDK2VwBCIEIGhlcmVmb3JldmVyLXN5bnRoZXRpYy1zdWJqZWN0LXYx\n"
    b"-----END PRIVATE KEY-----\n"
)


# --------------------------------------------------------------------------- #
# Whole-repo scan (the gate)                                                  #
# --------------------------------------------------------------------------- #


def test_repo_is_clean(core) -> None:
    """Actual archive-spec tree has zero violations (only the synthetic
    privkey is present and it is allow-listed)."""
    violations = core.scan(REPO_ROOT)
    assert violations == [], (
        "archive-spec tree contains private-key artifact(s) outside the "
        f"allow-list: {[v.path for v in violations]}"
    )


def test_synthetic_privkey_is_present_and_is_only_allowed_artifact(core) -> None:
    """Sanity: the one allow-listed file exists AND both heuristics
    would fire on it if the allow-list were empty. This prevents a
    future refactor from weakening either heuristic silently."""
    synth = REPO_ROOT / SYNTHETIC_PRIVKEY_REL
    assert synth.is_file(), f"synthetic privkey missing: {synth}"

    # With an empty allow-list the synthetic privkey must be detected.
    bare = core.scan(REPO_ROOT, allowed_paths=frozenset())
    detected = [v for v in bare if v.path == SYNTHETIC_PRIVKEY_REL]
    assert len(detected) == 1, (
        "synthetic privkey was not detected with an empty allow-list — "
        "detection heuristics may have regressed."
    )
    v = detected[0]
    assert "filename-match" in v.reasons
    assert "pkcs8-content" in v.reasons


# --------------------------------------------------------------------------- #
# Tmp-tree negative cases                                                     #
# --------------------------------------------------------------------------- #


def test_unlisted_privkey_filename_triggers(tmp_path, core) -> None:
    """A ``consent-privkey.pem`` at an unlisted path is a violation even
    if its body is empty."""
    (tmp_path / "somewhere").mkdir()
    bad = tmp_path / "somewhere" / "consent-privkey.pem"
    bad.write_bytes(b"")
    violations = core.scan(tmp_path)
    assert len(violations) == 1
    assert violations[0].path == "somewhere/consent-privkey.pem"
    assert "filename-match" in violations[0].reasons


def test_renamed_privkey_triggers_via_content(tmp_path, core) -> None:
    """The rename-bypass guard: a file whose basename does NOT match the
    pattern but whose body contains the PKCS8 preamble is still caught."""
    (tmp_path / "notes.txt").write_bytes(
        b"Just some notes, here's a reminder:\n" + PKCS8_PREAMBLE,
    )
    violations = core.scan(tmp_path)
    assert len(violations) == 1
    assert violations[0].path == "notes.txt"
    assert "pkcs8-content" in violations[0].reasons
    assert "filename-match" not in violations[0].reasons


def test_openssh_preamble_also_triggers(tmp_path, core) -> None:
    """Defense in depth: an OpenSSH-armored key is a leak too."""
    (tmp_path / "scratch.txt").write_bytes(
        b"-----BEGIN OPENSSH PRIVATE KEY-----\n"
        b"b3BlbnNzaC1rZXktdjEAAAAABG5vbmU=\n"
        b"-----END OPENSSH PRIVATE KEY-----\n",
    )
    violations = core.scan(tmp_path)
    assert len(violations) == 1
    assert violations[0].path == "scratch.txt"
    assert "pkcs8-content" in violations[0].reasons


def test_empty_tree_is_clean(tmp_path, core) -> None:
    assert core.scan(tmp_path) == []


def test_clean_tree_with_pubkey_only_is_fine(tmp_path, core) -> None:
    """Pub keys must not trigger the lint."""
    (tmp_path / "keys").mkdir()
    (tmp_path / "keys" / "consent-pubkey.pem").write_bytes(
        b"-----BEGIN PUBLIC KEY-----\nabc\n-----END PUBLIC KEY-----\n",
    )
    assert core.scan(tmp_path) == []


# --------------------------------------------------------------------------- #
# Allow-list semantics                                                        #
# --------------------------------------------------------------------------- #


def test_allowlist_is_path_exact_not_substring(tmp_path, core) -> None:
    """An attacker-crafted path whose tail looks like the allow-listed
    path must still be a violation."""
    evil = (
        tmp_path
        / "evil"
        / "examples"
        / "synthetic-subject"
        / "keys"
    )
    evil.mkdir(parents=True)
    (evil / "consent-privkey.pem").write_bytes(PKCS8_PREAMBLE)
    violations = core.scan(tmp_path)
    assert len(violations) == 1
    assert violations[0].path.startswith("evil/")
    assert "filename-match" in violations[0].reasons
    assert "pkcs8-content" in violations[0].reasons


def test_custom_allowlist_swallows_specified_path(tmp_path, core) -> None:
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / "consent-privkey.pem").write_bytes(PKCS8_PREAMBLE)
    violations = core.scan(
        tmp_path,
        allowed_paths=frozenset({"dir/consent-privkey.pem"}),
    )
    assert violations == []


def test_rotation_naming_is_matched_by_glob(tmp_path, core) -> None:
    """``consent-privkey.<rot>.pem`` should trigger the filename rule,
    for forward compatibility with key rotation in Phase 2+."""
    (tmp_path / "consent-privkey.2027-01.pem").write_bytes(b"")
    violations = core.scan(tmp_path)
    assert len(violations) == 1
    assert "filename-match" in violations[0].reasons


def test_star_privkey_glob_is_matched(tmp_path, core) -> None:
    (tmp_path / "alice.privkey.pem").write_bytes(b"")
    violations = core.scan(tmp_path)
    assert len(violations) == 1
    assert violations[0].path == "alice.privkey.pem"
    assert "filename-match" in violations[0].reasons


# --------------------------------------------------------------------------- #
# Skip-dir semantics                                                          #
# --------------------------------------------------------------------------- #


def test_skipped_dirs_are_not_scanned(tmp_path, core) -> None:
    """A stray privkey inside ``.venv`` or ``__pycache__`` is noise — our
    scan must not flag it (otherwise developers have to purge every
    local venv before pushing). The published repo never contains these
    dirs anyway (``.gitignore``)."""
    for skip in (".venv", "__pycache__", ".git"):
        d = tmp_path / skip / "lib"
        d.mkdir(parents=True)
        (d / "consent-privkey.pem").write_bytes(PKCS8_PREAMBLE)
    assert core.scan(tmp_path) == []


# --------------------------------------------------------------------------- #
# CLI smoke                                                                   #
# --------------------------------------------------------------------------- #


def test_cli_returns_zero_on_clean_tree(tmp_path, core, capsys) -> None:
    exit_code = core.main([str(tmp_path)])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "ok" in captured.out


def test_cli_returns_one_on_violation(tmp_path, core, capsys) -> None:
    (tmp_path / "consent-privkey.pem").write_bytes(PKCS8_PREAMBLE)
    exit_code = core.main([str(tmp_path)])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "real subject private key detected at consent-privkey.pem" in (
        captured.err
    )
    assert "filename-match+pkcs8-content" in captured.err


def test_cli_returns_two_on_missing_root(tmp_path, core, capsys) -> None:
    missing = tmp_path / "does-not-exist"
    exit_code = core.main([str(missing)])
    assert exit_code == 2
