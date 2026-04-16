"""SHA-256 Merkle tree per SPEC §6.1 + ADR-0006.

Construction:

    - Leaf hash = SHA-256(file bytes).
    - Sort leaves by path (lexicographic byte-wise).
    - Build a binary tree pairing left-to-right; at odd levels duplicate
      the last hash before pairing.
    - Parent = SHA-256(left || right). **No** RFC-6962 0x00/0x01 domain
      separation prefix. See ADR-0006.
    - The root is the single node at the top of the tree; an empty leaf
      set has no tree and a root of 32 zero bytes, but the SPEC treats an
      empty subject as a writer bug — we raise rather than silently
      returning the zero root.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True)
class Leaf:
    path: str
    sha256: bytes  # 32 raw bytes


@dataclass(frozen=True)
class MerkleResult:
    root: bytes
    height: int


class EmptyTree(ValueError):
    """Raised if the leaf set is empty; see SPEC §6.1."""


def hash_file(path: str) -> bytes:
    """SHA-256 of the file at ``path``, returned as 32 raw bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.digest()


def build_root(leaves: list[Leaf]) -> MerkleResult:
    """Build the Merkle tree and return root + height."""
    if not leaves:
        raise EmptyTree("merkle root undefined for empty leaf set")
    sorted_leaves = sorted(leaves, key=lambda lf: lf.path)
    level: list[bytes] = [lf.sha256 for lf in sorted_leaves]
    height = 0
    while len(level) > 1:
        height += 1
        if len(level) % 2 == 1:
            level = level + [level[-1]]
        next_level: list[bytes] = []
        for i in range(0, len(level), 2):
            next_level.append(hashlib.sha256(level[i] + level[i + 1]).digest())
        level = next_level
    return MerkleResult(root=level[0], height=height)
