"""RFC 8785 JSON Canonicalization Scheme — the subset we need.

The archive objects that get canonically serialized before signing are
restricted: they are JSON Schemas' worth of data (see ``archive-spec/schema/``),
made up of strings, numbers (integers only in practice), booleans, nulls,
arrays, and objects. This module implements a faithful-enough JCS per
RFC 8785 §3 for that input set. If a future schema ever stores
non-integer numbers, extend ``_serialize_number`` to the RFC 8785 §3.2.2.3
rules (ECMA-262 ``ToString(Number)`` with trimmed trailing zeros).

We intentionally do NOT pull in an external JCS library. The algorithm is
load-bearing for signature verification 80 years from now, and embedding
it in ~80 lines of stdlib code is the right durability trade-off.
"""

from __future__ import annotations

import json
import math
from typing import Any


class CanonicalJSONError(ValueError):
    """Raised when input cannot be canonicalized."""


def canonicalize(value: Any) -> bytes:
    """Return the RFC 8785 canonical JSON encoding of ``value`` as UTF-8 bytes."""
    out: list[str] = []
    _emit(value, out)
    return "".join(out).encode("utf-8")


def _emit(value: Any, out: list[str]) -> None:
    if value is None:
        out.append("null")
        return
    if value is True:
        out.append("true")
        return
    if value is False:
        out.append("false")
        return
    if isinstance(value, str):
        out.append(_serialize_string(value))
        return
    if isinstance(value, bool):  # pragma: no cover — handled above
        raise CanonicalJSONError("unreachable")
    if isinstance(value, int):
        out.append(str(value))
        return
    if isinstance(value, float):
        out.append(_serialize_number(value))
        return
    if isinstance(value, list) or isinstance(value, tuple):
        out.append("[")
        for i, item in enumerate(value):
            if i:
                out.append(",")
            _emit(item, out)
        out.append("]")
        return
    if isinstance(value, dict):
        # RFC 8785 §3.2.3: object members sorted by the UTF-16 code-unit
        # sequence of their key names. For the ASCII/BMP keys we use in this
        # archive format, a straight string sort over the UTF-16 encoding is
        # equivalent to sorting the keys' UTF-16 code-unit sequences, and
        # for characters outside the BMP we do the UTF-16 BE comparison.
        items = sorted(value.items(), key=lambda kv: _utf16_key(kv[0]))
        out.append("{")
        for i, (k, v) in enumerate(items):
            if not isinstance(k, str):
                raise CanonicalJSONError(f"non-string object key: {type(k).__name__}")
            if i:
                out.append(",")
            out.append(_serialize_string(k))
            out.append(":")
            _emit(v, out)
        out.append("}")
        return
    raise CanonicalJSONError(f"unsupported type for canonicalization: {type(value).__name__}")


def _utf16_key(s: str) -> bytes:
    # Big-endian UTF-16 code-unit sequence, per RFC 8785 §3.2.3.
    return s.encode("utf-16-be")


def _serialize_string(s: str) -> str:
    # RFC 8785 §3.2.2.2: the same escaping set as JSON, using short escapes
    # where defined; emit as UTF-8 otherwise.
    out = ['"']
    for ch in s:
        cp = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif cp == 0x08:
            out.append("\\b")
        elif cp == 0x09:
            out.append("\\t")
        elif cp == 0x0A:
            out.append("\\n")
        elif cp == 0x0C:
            out.append("\\f")
        elif cp == 0x0D:
            out.append("\\r")
        elif cp < 0x20:
            out.append(f"\\u{cp:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _serialize_number(x: float) -> str:
    # We do not emit NaN / Infinity (JSON does not cover them). Callers
    # should pre-reject.
    if math.isnan(x) or math.isinf(x):
        raise CanonicalJSONError("non-finite number")
    # For schemas that only ever use integers stored as Python floats
    # (e.g. 24.0), emit the integer form. Otherwise use shortest-round-trip
    # repr() via json.dumps for Phase 1; extend to full ECMA-262 ToString
    # when a schema needs it.
    if x.is_integer():
        return str(int(x))
    return json.dumps(x)
