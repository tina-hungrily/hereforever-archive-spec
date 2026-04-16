# Adapter Interface

Normative reference for the `complete / embed / judge` interface that
every adapter under `adapters/` MUST implement. See `SPEC.md` §10.1.

## Operations

```python
class Adapter:
    def complete(self, *,
                 model: str,
                 messages: list[Message],
                 temperature: float = 0.7,
                 max_output_tokens: int = 1024,
                 stop: list[str] | None = None) -> CompleteResult: ...

    def embed(self, *,
              model: str,
              texts: list[str]) -> EmbedResult: ...

    def judge(self, *,
              rubric: str,
              candidate: str,
              reference: str | None = None,
              context: dict | None = None) -> JudgeResult: ...
```

## Types

```python
@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str

@dataclass(frozen=True)
class CompleteResult:
    model: str                   # provider-qualified model id ACTUALLY used
    text: str
    stop_reason: Literal["end_turn", "max_tokens", "stop_sequence", "error", "other"]
    input_tokens: int
    output_tokens: int

@dataclass(frozen=True)
class EmbedResult:
    model: str
    vectors: list[list[float]]
    dimensions: int

@dataclass(frozen=True)
class JudgeResult:
    score: float                 # 0..1
    rationale: str
    criteria: dict[str, float] | None = None
```

## Required adapters at v1.0

See `SPEC.md` §10.2 and ADR-0010.

| Adapter           | Required at v1.0 | Notes                                    |
| ----------------- | ---------------- | ---------------------------------------- |
| `anthropic/`      | Yes              | Default for round-trip eval baseline.    |
| `openai/`         | Yes              | Used in provider-swap eval.              |
| `ollama/`         | Yes              | Open-weights liveness; ADR-0010.         |
| `stub/`           | Yes              | Deterministic CI stub.                   |

## Stability

Frozen at v1.0 per `SPEC.md` §10.4. New optional arguments MAY be added;
no removals or renames inside the deprecation window.
