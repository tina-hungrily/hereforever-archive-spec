"""adapters/anthropic — Anthropic API reference adapter.

Implements the INTERFACE.md contract against the Anthropic Messages API
(``POST /v1/messages``). Uses stdlib ``urllib.request`` only; no
``anthropic``/``requests`` runtime dep. That keeps the archive-spec
tool install set minimal and means a steward 80 years from now only
needs a Python 3.11+ stdlib + ``cryptography``/``jsonschema`` to run it.

Embeddings: Anthropic exposes no native ``/v1/embeddings`` route. When
``VOYAGE_API_KEY`` is set this adapter calls Voyage AI (Anthropic's
embedding-partner recommendation). Otherwise ``embed`` raises a clear
``NotImplementedError`` telling the caller to pair anthropic/complete
with openai/ollama/stub for embedding (all adapters share the same
``Message``/``EmbedResult`` types).

Judge: framed as a structured completion. The adapter parses the first
balanced JSON object out of the response. On parse failure the judge
returns score=0.5 with the raw response as rationale — eval runners
then see a neutral score rather than a crash.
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


DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-sonnet-4-6"
DEFAULT_EMBED_MODEL = "voyage-3"  # via Voyage; see MODELS.md.
DEFAULT_VOYAGE_BASE_URL = "https://api.voyageai.com"

StopReason = Literal["end_turn", "max_tokens", "stop_sequence", "error", "other"]


@dataclass
class AnthropicAdapter:
    api_key: str | None = None
    base_url: str = DEFAULT_BASE_URL
    version: str = DEFAULT_VERSION
    voyage_api_key: str | None = None
    voyage_base_url: str = DEFAULT_VOYAGE_BASE_URL
    timeout_s: float = 60.0
    max_retries: int = 3
    default_headers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.api_key is None:
            self.api_key = os.environ.get("ANTHROPIC_API_KEY")
        if self.voyage_api_key is None:
            self.voyage_api_key = os.environ.get("VOYAGE_API_KEY")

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
        if not self.api_key:
            raise RuntimeError(
                "anthropic adapter: ANTHROPIC_API_KEY not set. "
                "Pass api_key= or export ANTHROPIC_API_KEY."
            )

        system_parts: list[str] = []
        turns: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "system":
                system_parts.append(m.content)
            else:
                turns.append({"role": m.role, "content": m.content})

        payload: dict[str, Any] = {
            "model": model or DEFAULT_MODEL,
            "messages": turns,
            "max_tokens": max_output_tokens,
            "temperature": temperature,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if stop:
            payload["stop_sequences"] = list(stop)

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": self.version,
            "content-type": "application/json",
            **self.default_headers,
        }

        body = _http_json(
            "POST",
            f"{self.base_url}/v1/messages",
            headers=headers,
            json_body=payload,
            timeout_s=self.timeout_s,
            max_retries=self.max_retries,
        )

        blocks = body.get("content", [])
        text = "".join(
            b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
        )
        usage = body.get("usage", {}) or {}
        return CompleteResult(
            model=body.get("model", payload["model"]),
            text=text,
            stop_reason=_map_stop_reason(body.get("stop_reason")),
            input_tokens=int(usage.get("input_tokens", 0) or 0),
            output_tokens=int(usage.get("output_tokens", 0) or 0),
        )

    # -- embed -----------------------------------------------------------

    def embed(self, *, model: str, texts: list[str]) -> EmbedResult:
        if not self.voyage_api_key:
            raise NotImplementedError(
                "anthropic adapter has no native /v1/embeddings route. "
                "Set VOYAGE_API_KEY to use Voyage AI (Anthropic's embedding "
                "partner), or embed with the openai/ollama/stub adapter and "
                "complete with anthropic — all four share the same "
                "Message/EmbedResult types."
            )
        voyage_model = model or DEFAULT_EMBED_MODEL
        headers = {
            "authorization": f"Bearer {self.voyage_api_key}",
            "content-type": "application/json",
        }
        body = _http_json(
            "POST",
            f"{self.voyage_base_url}/v1/embeddings",
            headers=headers,
            json_body={"model": voyage_model, "input": list(texts)},
            timeout_s=self.timeout_s,
            max_retries=self.max_retries,
        )
        data = body.get("data", [])
        vectors = [list(entry.get("embedding", [])) for entry in data]
        dim = len(vectors[0]) if vectors else 0
        return EmbedResult(model=body.get("model", voyage_model), vectors=vectors, dimensions=dim)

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
        messages = [Message(role="user", content=prompt)]
        result = self.complete(
            model=DEFAULT_MODEL,
            messages=messages,
            temperature=0.0,
            max_output_tokens=512,
        )
        return _parse_judge_json(result.text)


# -----------------------------------------------------------------------------
# Loader entry point.
# -----------------------------------------------------------------------------


def build() -> AnthropicAdapter:
    return AnthropicAdapter()


Adapter = AnthropicAdapter


# -----------------------------------------------------------------------------
# Internal helpers shared with other reference adapters in this repo.
# (Duplicated rather than cross-imported so each adapter is a
# standalone loadable unit — see INTERFACE.md stability rules.)
# -----------------------------------------------------------------------------


def _http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any] | None,
    timeout_s: float,
    max_retries: int,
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
    # 1, 2, 4, 8 ... capped at 30.
    return min(30.0, 2.0**attempt)


def _map_stop_reason(value: str | None) -> StopReason:
    # Anthropic uses ``end_turn``, ``max_tokens``, ``stop_sequence``,
    # ``tool_use``. Map conservatively to INTERFACE.md's 5-literal set.
    mapping: dict[str, StopReason] = {
        "end_turn": "end_turn",
        "max_tokens": "max_tokens",
        "stop_sequence": "stop_sequence",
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
    """Extract the first balanced JSON object from ``text``.

    Handles leading/trailing prose and simple code fences. Does not
    handle arbitrarily-nested strings with escaped braces beyond the
    common case; eval judges are already defensive about parse errors.
    """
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
