from __future__ import annotations

from _common import canonical


def test_basic_object_sorted_keys():
    obj = {"b": 1, "a": 2}
    assert canonical.canonicalize(obj) == b'{"a":2,"b":1}'


def test_nested_objects():
    obj = {"x": {"b": 1, "a": [3, 2, 1]}, "n": None, "t": True, "f": False}
    out = canonical.canonicalize(obj)
    assert out == b'{"f":false,"n":null,"t":true,"x":{"a":[3,2,1],"b":1}}'


def test_strings_are_escaped():
    obj = {"s": "a\nb\\c\"d"}
    out = canonical.canonicalize(obj)
    assert out == b'{"s":"a\\nb\\\\c\\"d"}'


def test_unicode_preserved():
    obj = {"greet": "héllo"}
    # Canonical form keeps the utf-8 byte for 'é' (RFC 8785 emits literal).
    out = canonical.canonicalize(obj)
    assert out.decode("utf-8") == '{"greet":"héllo"}'


def test_empty_signatures_clears_array_in_place():
    env = {"id": "x", "signatures": [{"sig": "XYZ"}], "kind": "intake"}
    # Emulate the archive-spec pattern: caller clones + sets signatures
    # to [] before canonicalizing.
    payload_obj = dict(env)
    payload_obj["signatures"] = []
    out = canonical.canonicalize(payload_obj)
    assert b'"signatures":[]' in out
