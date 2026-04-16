"""Shared helpers for the archive-spec Phase 1 tools.

Each tool (verify-archive, rehydrate-corpus, twin-chat, cryptoshred) is a
directory containing ``__main__.py`` so that ``python tools/<name>`` works
per the tool READMEs. Those entry points add ``tools/`` to ``sys.path`` and
import from this ``_common`` package.

Keep this module stdlib+cryptography+jsonschema only. The SPEC §1.1
invariant — "no HereForEver-only tooling is required to read the archive"
— means the tools MUST NOT import from the product monorepo, and the
Phase 1 bar is that a cold reader with Python + ``pip install cryptography
jsonschema`` can run them.
"""

from __future__ import annotations

__all__: list[str] = []
