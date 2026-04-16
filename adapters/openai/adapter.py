"""adapters/openai — OpenAI API reference adapter.

Implements the INTERFACE.md contract against the OpenAI Chat Completions
and Embeddings APIs. Used as the swap counterpart in the provider-swap
eval (SPEC §10.3).

Stdlib-only HTTP (``urllib.request``) so the archive-spec tool install
set stays minimal. Configuration via env:

- ``OPENAI_API_KEY``                — required
- ``OPENAI_BASE_URL``               — defaults to https://api.openai.com/v1
- ``OPENAI_ORGANIZATION`` (optional) — sent as OpenAI-Organization header
- ``OPENAI_PROJECT``      (optional) — sent as OpenAI-Project header

Default model: ``gpt-5``. Default embedding model:
``text-embedding-3-small``. Both are pin-at-call-site; the adapter does
not hardcode behaviour. See MODELS.md.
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


DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-5"
DEFAULT_EMBED_MODEL = "text-embedding-3-small"

StopReason = Literal["end_turn", "max_tokens", "stop_sequence", "error", "other"]


@dataclass
class OpenAIAdapter:
    api_key: str | None = None
    base_url: str = DEFAULT_BASE_URL
    organization: str | None = None
    project: str | None = None
    timeout_s: float = 60.0
    max_retries: int = 3
    default_headers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.api_key is None:
            self.api_key = os.environ.get("OPENAI_API_KEY")
        if self.organization is None:
            self.organization = os.environ.get("OPENAI_ORGANIZATION")
        if self.project is None:
            self.project = os.environ.get("OPENAI_PROJECT")
        env_base = os.environ.get("OPENAI_BASE_URL")
        if env_base and self.base_url == DEFAULT_BASE_URL:
            self.base_url = env_base.rstrip("/")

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
                "openai adapter: OPENAI_API_KEY not set. "
                "Pass api_key= or export OPENAI_API_KEY."
            )

        payload: dict[str, Any] = {
            "model": model or DEFAULT_MODEL,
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
        if not self.api_key:
            raise RuntimeError("openai adapter: OPENAI_API_KEY not set.")
        payload = {"model": model or DEFAULT_EMBED_MODEL, "input": list(texts)}
        body = _http_json(
            "POST",
            f"{self.base_url}/embeddings",
            headers=self._auth_headers(),
            json_body=payload,
            timeout_s=self.timeout_s,
            max_retries=self.max_retries,
        )
        data = body.get("data", [])
        # OpenAI returns entries in request order with ``index`` fields;
        # sort defensively so ``vectors[i]`` corresponds to ``texts[i]``.
        data_sorted = sorted(data, key=lambda d: int(d.get("index", 0)))
        vectors = [list(entry.get("embedding", [])) for entry in data_sorted]
        dim = len(vectors[0]) if vectors else 0
        return EmbedResult(model=body.get("model", payload["model"]), vectors=vectors, dimensions=dim)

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
            model=DEFAULT_MODEL,
            messages=[Message(role="user", content=prompt)],
            temperature=0.0,
            max_output_tokens=512,
        )
        return _parse_judge_json(result.text)

    # -- internals -------------------------------------------------------

    def _auth_headers(self) -> dict[str, str]:
        h: dict[str, str] = {
            "authorization": f"Bearer {self.api_key}",
            "content-type": "application/json",
        }
        if self.organization:
            h["openai-organization"] = self.organization
        if self.project:
            h["openai-project"] = self.project
        h.update(self.default_headers)
        return h


# -----------------------------------------------------------------------------
# Loader entry point.
# -----------------------------------------------------------------------------


def build() -> OpenAIAdapter:
    return OpenAIAdapter()


Adapter = OpenAIAdapter


# -----------------------------------------------------------------------------
# Internal helpers.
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
    return min(30.0, 2.0**attempt)


def _map_finish_reason(value: str | None) -> StopReason:
    # OpenAI finish_reason: stop, length, content_filter, tool_calls,
    # function_call, null.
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
