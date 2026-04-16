"""adapters/ollama — open-weights reference adapter (ADR-0010).

Targets a local OpenAI-compatible chat-completions endpoint. Known good
servers: Ollama (`/v1/chat/completions`), llama.cpp HTTP server, vLLM
with `--api`, LM Studio. The adapter is intentionally coupled to the
OpenAI-shape protocol, not to any specific model file — the spec ships
a *contract*, not weights.

Completion / judge are stdlib HTTP (same shape as adapters/openai).

Embedding is the durability-critical path. Ollama exposes
`/v1/embeddings` but several open-weights serving stacks do not. The
adapter MUST:

1. Try `POST $OLLAMA_BASE_URL/v1/embeddings` first.
2. On 404/405 (route missing) OR on connection / decoding failure
   against that route specifically, fall back to a CPU-runnable
   sentence-transformers model bundled as an optional extra.

The sentence-transformers dependency is optional. Archive-spec tools
install lean by default; stewards who expect to rely on the
open-weights embedding fallback install the
`archive-spec-tools[adapters-openweights]` extra. We raise a clear
actionable error if the fallback is triggered without the extra.

Per ADR-0010 this adapter is **excluded** from the ≤ 5% provider-swap
fidelity bound (SPEC §10.3). Its CI gate is liveness only (non-empty
output, manifest still verifies) — HER-13's
`evals/open-weights-liveness.yaml`.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Literal

from _common.adapters import (  # type: ignore[import-not-found]
    CompleteResult,
    EmbedResult,
    JudgeResult,
    Message,
)


DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_MODEL = "llama3.1:8b-instruct"  # reviewed annually via ADR.
DEFAULT_FALLBACK_EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

StopReason = Literal["end_turn", "max_tokens", "stop_sequence", "error", "other"]


@dataclass
class OllamaAdapter:
    """Adapter targeting any OpenAI-compatible chat-completions server.

    The name ``OllamaAdapter`` is a reference to ADR-0010 — the adapter
    is not Ollama-specific.
    """

    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None  # optional; some servers require a bearer
    default_model: str = DEFAULT_MODEL
    fallback_embed_model: str = DEFAULT_FALLBACK_EMBED_MODEL
    timeout_s: float = 120.0  # local inference is slower than SaaS
    max_retries: int = 2
    default_headers: dict[str, str] = field(default_factory=dict)
    _embed_fallback: Any = field(default=None, init=False, repr=False)
    _embed_mode: str = field(default="unknown", init=False, repr=False)

    def __post_init__(self) -> None:
        env_base = os.environ.get("OLLAMA_BASE_URL")
        if env_base and self.base_url == DEFAULT_BASE_URL:
            self.base_url = env_base.rstrip("/")
        env_model = os.environ.get("OLLAMA_DEFAULT_MODEL")
        if env_model and self.default_model == DEFAULT_MODEL:
            self.default_model = env_model
        if self.api_key is None:
            # Some stacks accept arbitrary / unused keys. Only set header
            # if actually configured.
            self.api_key = os.environ.get("OLLAMA_API_KEY")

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
        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_output_tokens,
        }
        if stop:
            payload["stop"] = list(stop)

        body = _http_json(
            "POST",
            f"{self.base_url}/chat/completions",
            headers=self._auth_headers(),
            json_body=payload,
            timeout_s=self.timeout_s,
            max_retries=self.max_retries,
        )

        choices = body.get("choices", [])
        choice = choices[0] if choices else {}
        message = choice.get("message", {}) or {}
        text = message.get("content", "") or ""
        finish = choice.get("finish_reason")
        usage = body.get("usage", {}) or {}
        return CompleteResult(
            model=body.get("model", payload["model"]),
            text=text,
            stop_reason=_map_finish_reason(finish),
            input_tokens=int(usage.get("prompt_tokens", 0) or 0),
            output_tokens=int(usage.get("completion_tokens", 0) or 0),
        )

    # -- embed -----------------------------------------------------------

    def embed(self, *, model: str, texts: list[str]) -> EmbedResult:
        """Try the server's /v1/embeddings route first, else fall back.

        Fallback uses sentence-transformers (CPU) per ADR-0010.
        """
        if self._embed_mode in ("unknown", "server"):
            try:
                body = _http_json(
                    "POST",
                    f"{self.base_url}/embeddings",
                    headers=self._auth_headers(),
                    json_body={"model": model or self.default_model, "input": list(texts)},
                    timeout_s=self.timeout_s,
                    max_retries=self.max_retries,
                    retry_404_405=False,
                )
                data = sorted(body.get("data", []), key=lambda d: int(d.get("index", 0)))
                vectors = [list(entry.get("embedding", [])) for entry in data]
                if vectors and all(vectors):
                    self._embed_mode = "server"
                    return EmbedResult(
                        model=body.get("model", model or self.default_model),
                        vectors=vectors,
                        dimensions=len(vectors[0]),
                    )
                # Empty / malformed response — try fallback.
                self._embed_mode = "fallback"
            except _EmbedRouteMissing:
                self._embed_mode = "fallback"
            except RuntimeError as e:
                # Connection refused / DNS error on just-embeddings? Hard fail —
                # the server itself is unhealthy, falling back would mask that.
                # Only the explicit 404/405 path (server up, route missing)
                # counts as fallback-worthy.
                raise e

        return self._fallback_embed(texts=texts)

    # -- judge -----------------------------------------------------------

    def judge(
        self,
        *,
        rubric: str,
        candidate: str,
        reference: str | None = None,
        context: dict | None = None,
    ) -> JudgeResult:
        prompt = _compose_judge_prompt(rubric=rubric, candidate=candidate, reference=reference)
        result = self.complete(
            model=self.default_model,
            messages=[Message(role="user", content=prompt)],
            temperature=0.0,
            max_output_tokens=512,
        )
        return _parse_judge_json(result.text)

    # -- internals -------------------------------------------------------

    def _auth_headers(self) -> dict[str, str]:
        h: dict[str, str] = {"content-type": "application/json"}
        if self.api_key:
            h["authorization"] = f"Bearer {self.api_key}"
        h.update(self.default_headers)
        return h

    def _fallback_embed(self, *, texts: list[str]) -> EmbedResult:
        """Lazy-import sentence-transformers for the ADR-0010 fallback."""
        if self._embed_fallback is None:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
            except ImportError as e:
                raise RuntimeError(
                    "ollama adapter: server exposes no /v1/embeddings route "
                    "and sentence-transformers fallback is not installed. "
                    "Install it with: pip install "
                    "'archive-spec-tools[adapters-openweights]' — or point "
                    "OLLAMA_BASE_URL at a server that supports /v1/embeddings."
                ) from e
            self._embed_fallback = SentenceTransformer(self.fallback_embed_model)

        vectors_raw = self._embed_fallback.encode(list(texts), normalize_embeddings=True)
        vectors = [[float(x) for x in row] for row in vectors_raw]
        dim = len(vectors[0]) if vectors else 0
        return EmbedResult(model=self.fallback_embed_model, vectors=vectors, dimensions=dim)


# -----------------------------------------------------------------------------
# Loader entry point.
# -----------------------------------------------------------------------------


def build() -> OllamaAdapter:
    return OllamaAdapter()


Adapter = OllamaAdapter


# -----------------------------------------------------------------------------
# Internal helpers.
# -----------------------------------------------------------------------------


class _EmbedRouteMissing(Exception):
    """Raised when the server responds 404/405 to /v1/embeddings."""


def _http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any] | None,
    timeout_s: float,
    max_retries: int,
    retry_404_405: bool = True,
) -> dict[str, Any]:
    data = None
    if json_body is not None:
        data = json.dumps(json_body, separators=(",", ":")).encode("utf-8")
    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url=url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            status = e.code
            body = ""
            try:
                body = e.read().decode("utf-8")
            except Exception:
                pass
            if status in (404, 405) and not retry_404_405:
                raise _EmbedRouteMissing(f"{status} from {url}")
            last_err = RuntimeError(f"HTTP {status} from {url}: {body[:400]}")
            if status in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(_backoff_seconds(attempt))
                continue
            raise last_err from e
        except urllib.error.URLError as e:
            last_err = RuntimeError(f"URL error for {url}: {e}")
            if attempt < max_retries:
                time.sleep(_backoff_seconds(attempt))
                continue
            raise last_err from e
    assert last_err is not None  # pragma: no cover
    raise last_err


def _backoff_seconds(attempt: int) -> float:
    return min(30.0, 2.0**attempt)


def _map_finish_reason(value: str | None) -> StopReason:
    mapping: dict[str, StopReason] = {
        "stop": "end_turn",
        "length": "max_tokens",
        "content_filter": "error",
    }
    if value in mapping:
        return mapping[value]
    return "other"


def _compose_judge_prompt(
    *, rubric: str, candidate: str, reference: str | None
) -> str:
    lines = [
        "You are grading a candidate response against a rubric.",
        "Return ONLY a JSON object with fields:",
        '  {"score": <float in [0,1]>, "rationale": "<short string>"}',
        "No prose before or after the JSON. No markdown fences.",
        "",
        f"Rubric:\n{rubric}",
        "",
        f"Candidate:\n{candidate}",
    ]
    if reference is not None:
        lines.extend(["", f"Reference:\n{reference}"])
    return "\n".join(lines)


def _parse_judge_json(text: str) -> JudgeResult:
    obj = _extract_first_json_object(text)
    if obj is None:
        return JudgeResult(score=0.5, rationale=f"judge-parse-failed: {text[:200]}")
    try:
        score = float(obj.get("score", 0.5))
    except (TypeError, ValueError):
        score = 0.5
    score = max(0.0, min(1.0, score))
    rationale = str(obj.get("rationale", "")) or "no rationale"
    criteria = obj.get("criteria")
    if not isinstance(criteria, dict):
        criteria = None
    return JudgeResult(score=score, rationale=rationale, criteria=criteria)


def _extract_first_json_object(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                blob = text[start : i + 1]
                try:
                    return json.loads(blob)
                except json.JSONDecodeError:
                    return None
    return None
