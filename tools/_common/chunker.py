"""Sentence-window chunker v1 for rehydrate-corpus.

Mirrors the product-side chunker at commit 7f20a8c (HER-4). The token
count is a rough word count — good enough for Phase 1 retrieval; the
real tokenizer is adapter-specific and lives with the embedding model.

``chunker_version`` is frozen at ``"sentence-window-v1"``. Any change in
the output shape bumps that string (a writer-side change; no SPEC
change required because chunks are derivative per SPEC §5.3).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

CHUNKER_VERSION = "sentence-window-v1"

# Canonical UUIDv5 namespace for deterministic chunk IDs. ANY archive
# whose embeddings reference chunks by id MUST use this namespace when
# regenerating chunks downstream — otherwise rehydrate-corpus produces
# chunk ids that don't match the embeddings' `chunk_id` field and
# embedding inserts hit FK violations. Keep this in lockstep with
# CHUNKER_VERSION; bumping the chunker requires a new namespace.
CANONICAL_CHUNK_NAMESPACE = uuid.UUID("a1b2c3d4-5e6f-4788-9988-aabbccddeeff")

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"])")


@dataclass(frozen=True)
class Chunk:
    id: str
    subject_id: str
    response_id: str
    ordinal: int
    text: str
    token_count: int


def split_sentences(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]


def chunk_response(
    *,
    subject_id: str,
    response_id: str,
    transcript: str,
    window_sentences: int = 3,
    stride: int = 2,
    seed_ns: uuid.UUID | None = None,
) -> list[Chunk]:
    """Sentence-window chunker.

    - ``window_sentences``: sentences per chunk
    - ``stride``: overlap step between consecutive chunks
    - ``seed_ns``: optional UUIDv5 namespace to make chunk IDs
      deterministic for tests / round-trip evals.
    """
    sentences = split_sentences(transcript or "")
    if not sentences:
        return []

    out: list[Chunk] = []
    ordinal = 0
    i = 0
    ns = seed_ns
    while i < len(sentences):
        window = sentences[i : i + window_sentences]
        body = " ".join(window).strip()
        if not body:
            break
        token_count = max(1, len(body.split()))
        if ns is not None:
            chunk_id = str(uuid.uuid5(ns, f"{response_id}:{ordinal}"))
        else:
            chunk_id = str(uuid.uuid4())
        out.append(
            Chunk(
                id=chunk_id,
                subject_id=subject_id,
                response_id=response_id,
                ordinal=ordinal,
                text=body,
                token_count=token_count,
            )
        )
        ordinal += 1
        if i + window_sentences >= len(sentences):
            break
        i += stride
    return out
