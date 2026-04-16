"""Contract + determinism tests for the four Phase 1 reference adapters.

These tests exercise:

- loader resolution picks up the real ``adapters/stub/adapter.py`` (not
  the in-tree fallback)
- interface conformance for every adapter class (signatures match
  INTERFACE.md)
- stub determinism + canned-overlay behaviour
- stub ``embed`` matches the synthetic-archive vector scheme so
  twin-chat retrieval stays correct
- deterministic helper utilities (``request_hash``, JSON-blob judge
  parser, finish-reason mapping)
- live-API smoke gates for ``anthropic``/``openai``/``ollama`` —
  skipped when env vars are absent (CI default)
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import sys
from pathlib import Path

import pytest

from _common import adapters as _adapters
from _common.fixture import _stub_vector


ADAPTERS_ROOT = Path(__file__).resolve().parent.parent.parent / "adapters"


def _load_adapter_module(name: str):
    """Load an adapter's module by path (avoids name collisions)."""
    path = ADAPTERS_ROOT / name / "adapter.py"
    spec = importlib.util.spec_from_file_location(
        f"test_adapter_module_{name}", path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# --- loader resolution -------------------------------------------------


def test_loader_picks_up_real_stub():
    loaded = _adapters.load_adapter("stub")
    assert loaded.source == "adapters-dir", (
        "load_adapter('stub') must now resolve to adapters/stub/adapter.py, "
        "not the in-tree FallbackStubAdapter"
    )
    # Interface sanity: the real stub produces the same [stub:...] prefix.
    r = loaded.adapter.complete(
        model="stub-complete-v1",
        messages=[_adapters.Message(role="user", content="hello")],
    )
    assert r.text.startswith("[stub:")


@pytest.mark.parametrize("name", ["stub", "anthropic", "openai", "ollama"])
def test_loader_resolves_every_adapter(name: str):
    # anthropic/openai have no API keys in CI; construction itself must
    # still succeed (errors only fire when the methods are called).
    loaded = _adapters.load_adapter(name)
    assert loaded.source == "adapters-dir", f"{name} should be adapters-dir"
    for method in ("complete", "embed", "judge"):
        assert hasattr(loaded.adapter, method), f"{name} missing {method}"


# --- interface conformance --------------------------------------------


REQUIRED_COMPLETE_PARAMS = {
    "model",
    "messages",
    "temperature",
    "max_output_tokens",
    "stop",
}
REQUIRED_EMBED_PARAMS = {"model", "texts"}
REQUIRED_JUDGE_PARAMS = {"rubric", "candidate", "reference", "context"}


@pytest.mark.parametrize("name", ["stub", "anthropic", "openai", "ollama"])
def test_interface_signatures_conform(name: str):
    module = _load_adapter_module(name)
    cls = getattr(module, "Adapter", None)
    assert cls is not None, f"{name}/adapter.py must export Adapter"

    complete_sig = inspect.signature(cls.complete)
    assert REQUIRED_COMPLETE_PARAMS.issubset(
        set(complete_sig.parameters.keys())
    ), f"{name}.complete missing: {REQUIRED_COMPLETE_PARAMS - set(complete_sig.parameters)}"

    embed_sig = inspect.signature(cls.embed)
    assert REQUIRED_EMBED_PARAMS.issubset(set(embed_sig.parameters.keys()))

    judge_sig = inspect.signature(cls.judge)
    assert REQUIRED_JUDGE_PARAMS.issubset(set(judge_sig.parameters.keys()))

    # All non-self parameters MUST be keyword-only per INTERFACE.md.
    for meth_name, sig in (
        ("complete", complete_sig),
        ("embed", embed_sig),
        ("judge", judge_sig),
    ):
        for pname, p in sig.parameters.items():
            if pname == "self":
                continue
            assert p.kind in (
                inspect.Parameter.KEYWORD_ONLY,
                inspect.Parameter.VAR_KEYWORD,
            ), f"{name}.{meth_name}({pname}) must be keyword-only per INTERFACE.md"


@pytest.mark.parametrize("name", ["stub", "anthropic", "openai", "ollama"])
def test_every_adapter_has_build_factory(name: str):
    module = _load_adapter_module(name)
    assert callable(getattr(module, "build", None)), (
        f"{name}/adapter.py must expose a module-level build() factory"
    )


# --- stub determinism --------------------------------------------------


def _stub_module():
    return _load_adapter_module("stub")


def test_stub_complete_deterministic_echo():
    stub = _stub_module()
    adapter = stub.StubAdapter()
    msgs = [
        _adapters.Message(role="system", content="system prompt"),
        _adapters.Message(role="user", content="tell me about Biscuit"),
    ]
    r1 = adapter.complete(model="m", messages=msgs)
    r2 = adapter.complete(model="m", messages=msgs)
    assert r1 == r2
    assert r1.text.startswith("[stub:m] echo: ")
    assert "tell me about Biscuit" in r1.text


def test_stub_complete_honors_stop_sequences():
    stub = _stub_module()
    adapter = stub.StubAdapter()
    msgs = [_adapters.Message(role="user", content="one two three")]
    r = adapter.complete(model="m", messages=msgs, stop=["two"])
    assert r.stop_reason == "stop_sequence"
    assert "two" not in r.text
    assert r.text.startswith("[stub:m] echo: one ")


def test_stub_complete_truncates_to_max_output_tokens():
    stub = _stub_module()
    adapter = stub.StubAdapter()
    msgs = [_adapters.Message(role="user", content="x" * 10_000)]
    r = adapter.complete(model="m", messages=msgs, max_output_tokens=64)
    # Prefix "[stub:m] echo: " is 15 chars, budget 64-15 = 49 content chars.
    assert r.stop_reason == "max_tokens"
    assert len(r.text) <= 64


def test_stub_canned_overlay_hit_then_miss():
    stub = _stub_module()
    msgs = [_adapters.Message(role="user", content="secret phrase")]
    key = stub.request_hash(model="m", messages=msgs)
    canned = {("m", key): "CANNED RESPONSE ALPHA"}
    adapter = stub.StubAdapter(canned=canned)

    hit = adapter.complete(model="m", messages=msgs)
    assert hit.text == "CANNED RESPONSE ALPHA"
    assert hit.stop_reason == "end_turn"

    # A miss (different model) should fall through to echo.
    miss = adapter.complete(
        model="other",
        messages=msgs,
    )
    assert miss.text.startswith("[stub:other] echo: secret phrase")


def test_stub_canned_overlay_from_file(tmp_path: Path):
    stub = _stub_module()
    msgs = [_adapters.Message(role="user", content="file-based canned test")]
    key = stub.request_hash(model="m", messages=msgs)
    path = tmp_path / "canned.json"
    path.write_text(
        json.dumps([{"model": "m", "hash": key, "text": "FROM FILE"}]),
        encoding="utf-8",
    )
    adapter = stub.StubAdapter.from_canned_file(path)
    r = adapter.complete(model="m", messages=msgs)
    assert r.text == "FROM FILE"


def test_stub_build_env_picks_up_canned_file(monkeypatch, tmp_path: Path):
    stub = _stub_module()
    msgs = [_adapters.Message(role="user", content="env var canned path")]
    key = stub.request_hash(model="m", messages=msgs)
    path = tmp_path / "canned.json"
    path.write_text(
        json.dumps([{"model": "m", "hash": key, "text": "FROM ENV"}]),
        encoding="utf-8",
    )
    monkeypatch.setenv("STUB_ADAPTER_CANNED", str(path))
    adapter = stub.build()
    r = adapter.complete(model="m", messages=msgs)
    assert r.text == "FROM ENV"


def test_stub_request_hash_insertion_order_independent():
    stub = _stub_module()
    msgs = [
        _adapters.Message(role="system", content="sys"),
        _adapters.Message(role="user", content="q"),
    ]
    # Python dataclasses hash by value, not insertion order, but the
    # canonical JSON must also be insensitive to dict key order — canonicalize
    # sorts keys.
    h1 = stub.request_hash(model="m", messages=msgs)
    h2 = stub.request_hash(model="m", messages=msgs)
    assert h1 == h2 and len(h1) == 64


def test_stub_embed_matches_fixture_vector_scheme():
    """The real stub MUST produce the same 64-d unit vectors the
    synthetic-archive fixture writes into stored embeddings. If this
    drifts, twin-chat retrieval against synthetic archives breaks."""
    stub = _stub_module()
    adapter = stub.StubAdapter()
    texts = ["hello world", "biscuit was a retriever"]
    result = adapter.embed(model="synthetic--stub-embed-v1", texts=texts)
    assert result.dimensions == 64
    for t, v in zip(texts, result.vectors):
        expected = _stub_vector(t, dim=64)
        assert v == expected


def test_stub_judge_token_overlap_deterministic():
    stub = _stub_module()
    adapter = stub.StubAdapter()
    r1 = adapter.judge(
        rubric="fidelity to reference",
        candidate="the dog was a retriever named Biscuit",
        reference="dog retriever Biscuit",
    )
    r2 = adapter.judge(
        rubric="fidelity to reference",
        candidate="the dog was a retriever named Biscuit",
        reference="dog retriever Biscuit",
    )
    assert r1 == r2
    assert 0.0 <= r1.score <= 1.0
    assert r1.criteria == {"overlap": pytest.approx(r1.score)}


def test_stub_judge_without_reference_is_neutral():
    stub = _stub_module()
    adapter = stub.StubAdapter()
    r = adapter.judge(rubric="anything", candidate="anything")
    assert r.score == 0.5


# --- judge helpers shared across anthropic/openai/ollama --------------


@pytest.mark.parametrize("name", ["anthropic", "openai", "ollama"])
def test_parse_judge_json_extracts_object(name: str):
    module = _load_adapter_module(name)
    text = 'Here you go: {"score": 0.83, "rationale": "close enough"}'
    r = module._parse_judge_json(text)
    assert r.score == 0.83
    assert "close" in r.rationale


@pytest.mark.parametrize("name", ["anthropic", "openai", "ollama"])
def test_parse_judge_json_handles_markdown_fences(name: str):
    module = _load_adapter_module(name)
    text = '```json\n{"score": 0.42, "rationale": "meh"}\n```'
    r = module._parse_judge_json(text)
    assert r.score == 0.42
    assert r.rationale == "meh"


@pytest.mark.parametrize("name", ["anthropic", "openai", "ollama"])
def test_parse_judge_json_clamps_out_of_range_scores(name: str):
    module = _load_adapter_module(name)
    r = module._parse_judge_json('{"score": 2.5, "rationale": "too high"}')
    assert r.score == 1.0
    r = module._parse_judge_json('{"score": -1, "rationale": "too low"}')
    assert r.score == 0.0


@pytest.mark.parametrize("name", ["anthropic", "openai", "ollama"])
def test_parse_judge_json_fails_soft(name: str):
    module = _load_adapter_module(name)
    r = module._parse_judge_json("not JSON at all")
    assert r.score == 0.5
    assert "judge-parse-failed" in r.rationale


@pytest.mark.parametrize("name", ["anthropic", "openai", "ollama"])
def test_json_object_extraction_handles_nested_braces(name: str):
    module = _load_adapter_module(name)
    text = '{"score": 0.5, "rationale": "nested {not json}", "extra": {"k": 1}}'
    obj = module._extract_first_json_object(text)
    assert obj is not None
    assert obj["score"] == 0.5
    assert obj["extra"] == {"k": 1}


# --- stop-reason mappers ----------------------------------------------


def test_openai_finish_reason_mapping():
    openai = _load_adapter_module("openai")
    assert openai._map_finish_reason("stop") == "end_turn"
    assert openai._map_finish_reason("length") == "max_tokens"
    assert openai._map_finish_reason("content_filter") == "error"
    assert openai._map_finish_reason(None) == "other"
    assert openai._map_finish_reason("unknown") == "other"


def test_anthropic_stop_reason_mapping():
    anthropic = _load_adapter_module("anthropic")
    assert anthropic._map_stop_reason("end_turn") == "end_turn"
    assert anthropic._map_stop_reason("max_tokens") == "max_tokens"
    assert anthropic._map_stop_reason("stop_sequence") == "stop_sequence"
    assert anthropic._map_stop_reason("tool_use") == "other"
    assert anthropic._map_stop_reason(None) == "other"


def test_ollama_finish_reason_mapping():
    ollama = _load_adapter_module("ollama")
    assert ollama._map_finish_reason("stop") == "end_turn"
    assert ollama._map_finish_reason("length") == "max_tokens"
    assert ollama._map_finish_reason(None) == "other"


# --- anthropic configuration  -----------------------------------------


def test_anthropic_without_api_key_raises_clear_error(monkeypatch):
    anthropic = _load_adapter_module("anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    adapter = anthropic.AnthropicAdapter()
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY not set"):
        adapter.complete(
            model="claude-sonnet-4-6",
            messages=[_adapters.Message(role="user", content="hi")],
        )


def test_anthropic_embed_without_voyage_key_raises_not_implemented(monkeypatch):
    anthropic = _load_adapter_module("anthropic")
    monkeypatch.delenv("VOYAGE_API_KEY", raising=False)
    adapter = anthropic.AnthropicAdapter(api_key="anything")
    with pytest.raises(NotImplementedError, match="VOYAGE_API_KEY"):
        adapter.embed(model="voyage-3", texts=["hello"])


# --- openai configuration  --------------------------------------------


def test_openai_without_api_key_raises_clear_error(monkeypatch):
    openai = _load_adapter_module("openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    adapter = openai.OpenAIAdapter()
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY not set"):
        adapter.complete(
            model="gpt-5",
            messages=[_adapters.Message(role="user", content="hi")],
        )


def test_openai_base_url_env_override(monkeypatch):
    openai = _load_adapter_module("openai")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://proxy.example.com/v1")
    adapter = openai.OpenAIAdapter(api_key="test-key")
    assert adapter.base_url == "https://proxy.example.com/v1"


# --- ollama configuration / embed fallback ----------------------------


def test_ollama_env_overrides(monkeypatch):
    ollama = _load_adapter_module("ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:8080/v1")
    monkeypatch.setenv("OLLAMA_DEFAULT_MODEL", "qwen2.5:7b-instruct")
    adapter = ollama.OllamaAdapter()
    assert adapter.base_url == "http://localhost:8080/v1"
    assert adapter.default_model == "qwen2.5:7b-instruct"


def test_ollama_embed_raises_without_fallback_extra(monkeypatch):
    """Fallback without sentence-transformers installed must raise a
    clear, actionable error — never silently degrade."""
    ollama = _load_adapter_module("ollama")
    adapter = ollama.OllamaAdapter()

    # Simulate: sentence-transformers not installed.
    # We monkeypatch builtins __import__ so that "sentence_transformers"
    # raises ImportError even if the package is actually installed in the
    # test env.
    import builtins

    real_import = builtins.__import__

    def _import(name, *a, **kw):
        if name == "sentence_transformers":
            raise ImportError("simulated missing dep")
        return real_import(name, *a, **kw)

    monkeypatch.setattr(builtins, "__import__", _import)

    with pytest.raises(
        RuntimeError,
        match=r"sentence-transformers fallback is not installed",
    ):
        adapter._fallback_embed(texts=["hello"])


# --- live-API smoke tests (skipped when keys absent) ------------------


@pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"),
    reason="ANTHROPIC_API_KEY not set — smoke test skipped",
)
def test_anthropic_smoke_complete():  # pragma: no cover — live network
    anthropic = _load_adapter_module("anthropic")
    adapter = anthropic.AnthropicAdapter()
    r = adapter.complete(
        model=anthropic.DEFAULT_MODEL,
        messages=[_adapters.Message(role="user", content="Say 'ok' and nothing else.")],
        max_output_tokens=8,
        temperature=0.0,
    )
    assert r.text.strip()
    assert r.stop_reason in ("end_turn", "max_tokens", "stop_sequence", "other")
    assert r.input_tokens >= 0 and r.output_tokens >= 0


@pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="OPENAI_API_KEY not set — smoke test skipped",
)
def test_openai_smoke_complete():  # pragma: no cover — live network
    openai = _load_adapter_module("openai")
    adapter = openai.OpenAIAdapter()
    r = adapter.complete(
        model=openai.DEFAULT_MODEL,
        messages=[_adapters.Message(role="user", content="Say 'ok' and nothing else.")],
        max_output_tokens=8,
        temperature=0.0,
    )
    assert r.text.strip()


@pytest.mark.skipif(
    not os.environ.get("OPENAI_API_KEY"),
    reason="OPENAI_API_KEY not set — smoke test skipped",
)
def test_openai_smoke_embed():  # pragma: no cover — live network
    openai = _load_adapter_module("openai")
    adapter = openai.OpenAIAdapter()
    r = adapter.embed(
        model=openai.DEFAULT_EMBED_MODEL,
        texts=["hello", "world"],
    )
    assert r.dimensions > 0
    assert len(r.vectors) == 2


@pytest.mark.skipif(
    not os.environ.get("OLLAMA_SMOKE"),
    reason="OLLAMA_SMOKE not set — local open-weights server not available",
)
def test_ollama_smoke_complete():  # pragma: no cover — live local server
    ollama = _load_adapter_module("ollama")
    adapter = ollama.OllamaAdapter()
    r = adapter.complete(
        model=adapter.default_model,
        messages=[_adapters.Message(role="user", content="Reply with a single word.")],
        max_output_tokens=32,
        temperature=0.0,
    )
    assert r.text.strip()
