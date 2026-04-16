"""lint-privkeys CLI entry point.

Runnable as ``python tools/lint-privkeys [<root>]``. Python's
directory-as-script mode prepends this directory to ``sys.path`` and
runs ``__main__.py``; we add the parent ``tools/`` dir so that the
shared ``_common`` package resolves (kept consistent with the other
tool CLIs even though this script does not currently import
``_common``).
"""

from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_TOOLS = _HERE.parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from core import main  # noqa: E402  (sys.path wiring precedes this import)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
