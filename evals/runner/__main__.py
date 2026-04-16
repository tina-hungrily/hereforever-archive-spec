"""Runner CLI entry point.

Invokable as ``python evals/runner <manifest.yaml>`` from the
archive-spec/ root. Python's directory-as-script mode prepends this
directory to ``sys.path``; we hoist the parent ``evals/`` so the
``runner`` package itself is importable, then dispatch to ``core.main``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent           # archive-spec/evals/runner
_EVALS = _HERE.parent                              # archive-spec/evals
if str(_EVALS) not in sys.path:
    sys.path.insert(0, str(_EVALS))

from runner.core import main  # noqa: E402  (sys.path wiring precedes this)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
