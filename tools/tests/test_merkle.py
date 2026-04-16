from __future__ import annotations

import hashlib

import pytest

from _common import merkle


def _h(label: str) -> bytes:
    return hashlib.sha256(label.encode()).digest()


def test_single_leaf_root_is_leaf_hash():
    leaves = [merkle.Leaf(path="a", sha256=_h("a"))]
    result = merkle.build_root(leaves)
    assert result.root == _h("a")
    assert result.height == 0


def test_two_leaves_root_matches_manual_parent():
    leaves = [
        merkle.Leaf(path="b", sha256=_h("b")),
        merkle.Leaf(path="a", sha256=_h("a")),  # deliberately unsorted
    ]
    result = merkle.build_root(leaves)
    # sort order is "a" then "b" after lexicographic sort
    expected = hashlib.sha256(_h("a") + _h("b")).digest()
    assert result.root == expected
    assert result.height == 1


def test_odd_level_duplicates_last_hash():
    leaves = [merkle.Leaf(path=f"{i}", sha256=_h(str(i))) for i in range(3)]
    # paths sort as "0" "1" "2"; level 0 = [h0, h1, h2]; duplicate h2;
    # level 1 = [ H(h0|h1), H(h2|h2) ]; level 2 = [ H(L|R) ]
    h0, h1, h2 = _h("0"), _h("1"), _h("2")
    p1 = hashlib.sha256(h0 + h1).digest()
    p2 = hashlib.sha256(h2 + h2).digest()
    expected = hashlib.sha256(p1 + p2).digest()
    result = merkle.build_root(leaves)
    assert result.root == expected
    assert result.height == 2


def test_empty_tree_raises():
    with pytest.raises(merkle.EmptyTree):
        merkle.build_root([])


def test_root_deterministic_across_input_order():
    # Shuffling the input order MUST NOT change the root.
    leaves_a = [merkle.Leaf(path=str(i), sha256=_h(str(i))) for i in range(7)]
    leaves_b = list(reversed(leaves_a))
    assert merkle.build_root(leaves_a).root == merkle.build_root(leaves_b).root
