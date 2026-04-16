"""Adapter loader.

HER-10 ships a minimal in-tree fallback StubAdapter so that twin-chat
works independently of HER-11 (adapters/). When the adapters/ sibling
package is populated, we dynamic-import ``adapters.<name>`` and look for
a module-level ``Adapter`` class that conforms to
``adapters/INTERFACE.md`` (``complete``, ``embed``, ``judge``).
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal, Protocol


Role = Literal["system", "user", "assistant"]
StopReason = Literal["end_turn", "max_tokens", "stop_sequence", "error", "other"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class CompleteResult:
    model: str
    text: str
    stop_reason: StopReason
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class EmbedResult:
    model: str
    vectors: list[list[float]]
    dimensions: int


@dataclass(frozen=True)
class JudgeResult:
    score: float
    rationale: str
    criteria: dict[str, float] | None = None


class Adapter(Protocol):  # pragma: no cover — structural only
    def complete(self, *, model: str, messages: list[Message],
                 temperature: float = 0.7,
                 max_output_tokens: int = 1024,
                 stop: list[str] | None = None) -> CompleteResult: ...

    def embed(self, *, model: str, texts: list[str]) -> EmbedResult: ...

    def judge(self, *, rubric: str, candidate: str,
              reference: str | None = None,
              context: dict | None = None) -> JudgeResult: ...


# -----------------------------------------------------------------------------
# Fallback stub adapter (local, deterministic).
# -----------------------------------------------------------------------------


STUB_EMBED_DIM = 64


class FallbackStubAdapter:
    """Deterministic in-tree stub used when ``adapters/`` is not yet built.

    This adapter is *only* for Phase 1 twin-chat wiring and CI tests.
    Production / eval callers should use the real ``adapters/stub/`` from
    HER-11 once it ships; that module will be found by
    :func:`load_adapter`.
    """

    def complete(self, *, model: str, messages: list[Message],
                 temperature: float = 0.7,
                 max_output_tokens: int = 1024,
                 stop: list[str] | None = None) -> CompleteResult:
        # Echo the last user message prefixed with a persona-ish preamble so
        # twin-chat tests have something deterministic to assert against.
        last_user = next((m.content for m in reversed(messages)
                          if m.role == "user"), "")
        text = f"[stub:{model}] echo: {last_user[:max(0, max_output_tokens - 32)]}"
        return CompleteResult(
            model=model,
            text=text,
            stop_reason="end_turn",
            input_tokens=sum(len(m.content) for m in messages) // 4,
            output_tokens=len(text) // 4,
        )

    def embed(self, *, model: str, texts: list[str]) -> EmbedResult:
        vectors = [_deterministic_vector(t, STUB_EMBED_DIM) for t in texts]
        return EmbedResult(model=model, vectors=vectors, dimensions=STUB_EMBED_DIM)

    def judge(self, *, rubric: str, candidate: str,
              reference: str | None = None,
              context: dict | None = None) -> JudgeResult:
        # Deterministic toy judge: overlap ratio between candidate + reference.
        if reference is None:
            return JudgeResult(score=0.5, rationale="no reference provided; neutral")
        cand_tokens = set(candidate.lower().split())
        ref_tokens = set(reference.lower().split())
        if not ref_tokens:
            return JudgeResult(score=0.5, rationale="empty reference; neutral")
        overlap = len(cand_tokens & ref_tokens) / len(ref_tokens)
        return JudgeResult(score=overlap, rationale=f"token overlap {overlap:.2f}",
                           criteria={"overlap": overlap})


def _deterministic_vector(text: str, dim: int) -> list[float]:
    # SHA-256 stream → floats in [-1, 1]. Normalised to unit length so
    # cosine similarity behaves.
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


# -----------------------------------------------------------------------------
# Adapter registry / loader.
# -----------------------------------------------------------------------------


@dataclass
class LoadedAdapter:
    name: str
    adapter: Adapter
    source: Literal["adapters-dir", "fallback-stub"]
    notes: list[str] = field(default_factory=list)


def load_adapter(
    name: str,
    *,
    archive_spec_root: Path | None = None,
    allow_fallback: bool = True,
) -> LoadedAdapter:
    """Resolve an adapter by name.

    Resolution order:
      1. ``adapters/<name>/adapter.py`` in ``archive_spec_root`` (when the
         HER-11 sibling package has landed).
      2. In-tree :class:`FallbackStubAdapter` — only if ``name == "stub"`` or
         ``allow_fallback`` is set (in which case we emit a loud note).
    """
    if archive_spec_root is None:
        archive_spec_root = Path(__file__).resolve().parent.parent.parent  # archive-spec/
    adapter_dir = archive_spec_root / "adapters" / name
    module_file = adapter_dir / "adapter.py"

    if module_file.exists():
        module = _load_module_from_path(f"archive_spec_adapter_{name}", module_file)
        factory: Callable[[], Adapter] | None = getattr(module, "build", None)
        if factory is None:
            cls = getattr(module, "Adapter", None)
            if cls is None:
                raise ImportError(
                    f"adapters/{name}/adapter.py missing build() or Adapter class")
            factory = cls  # type: ignore[assignment]
        return LoadedAdapter(name=name, adapter=factory(), source="adapters-dir")

    if name == "stub" or allow_fallback:
        notes = []
        if name != "stub":
            notes.append(
                f"adapters/{name}/ not yet implemented; see HER-11. "
                f"Falling back to the deterministic in-tree stub."
            )
        return LoadedAdapter(
            name=name,
            adapter=FallbackStubAdapter(),
            source="fallback-stub",
            notes=notes,
        )

    raise FileNotFoundError(
        f"adapter {name!r} not found at {module_file} and fallback disabled")


def _load_module_from_path(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot spec {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        raise ValueError("dim mismatch")
    num = sum(x * y for x, y in zip(a, b))
    den_a = math.sqrt(sum(x * x for x in a))
    den_b = math.sqrt(sum(y * y for y in b))
    if den_a == 0 or den_b == 0:
        return 0.0
    return num / (den_a * den_b)
