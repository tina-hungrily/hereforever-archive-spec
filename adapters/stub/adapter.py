"""adapters/stub — deterministic test adapter.

Implements the INTERFACE.md contract with byte-identical outputs across
runs. Uses an optional canned overlay keyed by
``(model, sha256(canonical_json({"model": model, "messages": messages})))``.
When a canned entry is missing we fall through to a deterministic echo
shape — ``[stub:<model>] echo: <last-user-text>`` — that is
load-bearing for the existing twin-chat test suite.

Embedding dimension is pinned at 64 so it matches the SHA-256-derived
vectors the synthetic archive fixture writes into stored embeddings.
Any change here is a one-way door for existing fixtures — bump with an
ADR.

This adapter MUST NOT be used as a runtime fallback. It is a CI /
test-only artifact.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

# These types live in the tool _common/ package. Tool entrypoints already
# put archive-spec/tools/ on sys.path before the loader imports an
# adapter, and the loader itself lives inside _common.adapters — so
# _common is always importable from here.
from _common.adapters import (  # type: ignore[import-not-found]
    CompleteResult,
    EmbedResult,
    JudgeResult,
    Message,
)
from _common.canonical import canonicalize  # type: ignore[import-not-found]


EMBED_DIM = 64  # pinned — see synthetic-archive fixture.

StopReason = Literal["end_turn", "max_tokens", "stop_sequence", "error", "other"]


@dataclass
class StubAdapter:
    """Deterministic echo adapter with optional canned overlay.

    Construction:
        StubAdapter()                                     # echo only
        StubAdapter(canned={("model-id", <sha256_hex>): "...canned..."})
        StubAdapter.from_canned_file(Path("canned.json"))
    """

    canned: dict[tuple[str, str], str] = field(default_factory=dict)

    # -- complete --------------------------------------------------------

    def complete(
        self,
        *,
        model: str,
        messages: list[Message],
        temperature: float = 0.7,
        max_output_tokens: int = 1024,
        stop: list[str] | None = None,
    ) -> CompleteResult:
        key = request_hash(model=model, messages=messages)
        canned_text = self.canned.get((model, key))

        if canned_text is not None:
            text = canned_text
            stop_reason: StopReason = "end_turn"
        else:
            last_user = next(
                (m.content for m in reversed(messages) if m.role == "user"),
                "",
            )
            # Trim room for the fixed prefix so we never exceed
            # max_output_tokens worth of characters. (Characters, not
            # tokens — the stub does not tokenize.)
            prefix = f"[stub:{model}] echo: "
            budget = max(0, max_output_tokens - len(prefix))
            text = prefix + last_user[:budget]
            stop_reason = "end_turn" if len(last_user) <= budget else "max_tokens"

        # Honor stop sequences deterministically.
        if stop:
            for s in stop:
                idx = text.find(s)
                if idx != -1:
                    text = text[:idx]
                    stop_reason = "stop_sequence"
                    break

        return CompleteResult(
            model=model,
            text=text,
            stop_reason=stop_reason,
            input_tokens=sum(len(m.content) for m in messages) // 4,
            output_tokens=len(text) // 4,
        )

    # -- embed -----------------------------------------------------------

    def embed(self, *, model: str, texts: list[str]) -> EmbedResult:
        vectors = [deterministic_vector(t, EMBED_DIM) for t in texts]
        return EmbedResult(model=model, vectors=vectors, dimensions=EMBED_DIM)

    # -- judge -----------------------------------------------------------

    def judge(
        self,
        *,
        rubric: str,
        candidate: str,
        reference: str | None = None,
        context: dict | None = None,
    ) -> JudgeResult:
        if reference is None:
            return JudgeResult(score=0.5, rationale="no reference; neutral")
        cand_tokens = set(_tokenize(candidate))
        ref_tokens = set(_tokenize(reference))
        if not ref_tokens:
            return JudgeResult(score=0.5, rationale="empty reference; neutral")
        overlap = len(cand_tokens & ref_tokens) / len(ref_tokens)
        return JudgeResult(
            score=overlap,
            rationale=f"token overlap {overlap:.2f}",
            criteria={"overlap": overlap},
        )

    # -- construction helpers -------------------------------------------

    @classmethod
    def from_canned_file(cls, path: Path) -> "StubAdapter":
        """Load canned outputs from a JSON file.

        File shape (arrays of entries, so keys with embedded ``:`` are
        safe):
            [{"model": "m", "hash": "<sha256_hex>", "text": "..."}, ...]
        """
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        canned: dict[tuple[str, str], str] = {}
        for entry in data:
            canned[(entry["model"], entry["hash"])] = entry["text"]
        return cls(canned=canned)


# -----------------------------------------------------------------------------
# Deterministic helpers.
# -----------------------------------------------------------------------------


def request_hash(*, model: str, messages: list[Message]) -> str:
    """SHA-256 hex of the RFC-8785 canonical form of the request.

    Canonicalization ensures insertion-order / whitespace cannot change
    the key. Uses the same canonicalizer the archive manifests use.
    """
    payload = {
        "model": model,
        "messages": [{"role": m.role, "content": m.content} for m in messages],
    }
    return hashlib.sha256(canonicalize(payload)).hexdigest()


def deterministic_vector(text: str, dim: int = EMBED_DIM) -> list[float]:
    """SHA-256 → dim-wide vector in [-1, 1], unit-normalised.

    Must match ``_common.fixture._stub_vector`` (and the fallback
    stub's ``_deterministic_vector``) for existing synthetic archives
    to cosine-compare correctly.
    """
    buf = bytearray()
    counter = 0
    h = hashlib.sha256(text.encode("utf-8")).digest()
    while len(buf) < dim * 4:
        buf.extend(hashlib.sha256(h + counter.to_bytes(4, "big")).digest())
        counter += 1
    raw = [int.from_bytes(buf[i * 4 : (i + 1) * 4], "big") for i in range(dim)]
    vec = [((v / (2**32 - 1)) * 2) - 1 for v in raw]
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _tokenize(text: str) -> list[str]:
    return [t for t in text.lower().split() if t]


# -----------------------------------------------------------------------------
# Loader entry point.
# -----------------------------------------------------------------------------


def build() -> StubAdapter:
    """Factory called by ``_common.adapters.load_adapter('stub')``.

    Respects ``STUB_ADAPTER_CANNED``: if set, load canned outputs from
    that file path. Otherwise return an echo-only stub.
    """
    canned_path = os.environ.get("STUB_ADAPTER_CANNED")
    if canned_path:
        return StubAdapter.from_canned_file(Path(canned_path))
    return StubAdapter()


# Also expose as ``Adapter`` so the loader's fallback lookup
# (``getattr(module, "Adapter")``) works if a caller skips ``build``.
Adapter = StubAdapter
