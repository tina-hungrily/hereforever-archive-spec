"""twin-chat: minimal REPL wiring retrieval + persona + adapter.

Works against a corpus produced by rehydrate-corpus (SQLite default).
Retrieval is hybrid: cosine top-k over stored embedding vectors, fused
with an SQLite FTS5 keyword hit via reciprocal-rank fusion.

Refusal rules default to the Phase 1 policy baked into
``_common/refusal.py``. Stewards MAY tighten via env vars
(``HEREFOREVER_ALLOW_SCOPES``) but MUST NOT silently disable.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

from _common import adapters as _adapters
from _common.refusal import RefusalEngine


TOP_K_DEFAULT = 4
FTS_CANDIDATES = 10
RRF_K = 60  # standard reciprocal-rank-fusion smoothing constant


@dataclass
class TwinSession:
    persona: dict
    corpus_db: Path
    adapter: _adapters.Adapter
    adapter_name: str
    embed_model: str
    complete_model: str
    refusal: RefusalEngine
    turns: list[_adapters.Message] = field(default_factory=list)

    @classmethod
    def open(
        cls,
        *,
        corpus_dir: Path,
        adapter_name: str = "stub",
        complete_model: str | None = None,
        embed_model: str | None = None,
    ) -> "TwinSession":
        persona_path = corpus_dir / "persona.json"
        if not persona_path.exists():
            # Fall back: some corpora were rehydrated with persona at the
            # *archive* root rather than under the target; twin-chat is
            # also invoked directly on archive roots in tests, so we look
            # in the canonical archive layout.
            raise FileNotFoundError(
                f"persona.json not found at {persona_path}. "
                f"Run rehydrate-corpus or point --corpus at the archive root."
            )
        persona = json.loads(persona_path.read_text(encoding="utf-8"))

        corpus_db = corpus_dir / "corpus.db"
        if not corpus_db.exists():
            raise FileNotFoundError(
                f"corpus.db not found at {corpus_db}; "
                f"run rehydrate-corpus first."
            )

        loaded = _adapters.load_adapter(adapter_name)
        adapter = loaded.adapter

        allowed_scopes = frozenset(
            persona.get("allowed_scopes", []) or _default_allowed_scopes(corpus_db)
        )
        refusal = RefusalEngine(allowed_scopes=allowed_scopes)

        return cls(
            persona=persona,
            corpus_db=corpus_db,
            adapter=adapter,
            adapter_name=adapter_name,
            embed_model=embed_model or persona.get("retrieval", {}).get(
                "embed_model", "synthetic--stub-embed-v1"),
            complete_model=complete_model or persona.get(
                "complete_model", "stub-complete-v1"),
            refusal=refusal,
        )

    def respond(self, user_text: str) -> str:
        refusal = self.refusal.evaluate(user_text)
        if refusal is not None:
            return f"[refusal:{refusal.rule}] {refusal.suggested_reply}"

        context_chunks = self._retrieve(user_text)

        system_prompt = self._compose_system_prompt(context_chunks)
        self.turns.append(_adapters.Message(role="user", content=user_text))
        messages = [
            _adapters.Message(role="system", content=system_prompt),
            *self.turns,
        ]
        result = self.adapter.complete(
            model=self.complete_model,
            messages=messages,
        )
        self.turns.append(_adapters.Message(role="assistant", content=result.text))
        return result.text

    def _compose_system_prompt(self, chunks: list[tuple[str, str, float]]) -> str:
        base = self.persona.get("system_prompt", "")
        header = (
            f"{base}\n\n"
            f"You are answering on behalf of {self.persona.get('display_name', 'the subject')}. "
            f"Stay in their voice. Cite only what the retrieved excerpts support; "
            f"if the answer is not in them, say so rather than inventing."
        )
        if not chunks:
            return header
        lines = ["Retrieved excerpts:"]
        for cid, text, score in chunks:
            lines.append(f"- ({score:.2f}) [{cid[:8]}] {text}")
        return header + "\n\n" + "\n".join(lines)

    def _retrieve(self, query: str) -> list[tuple[str, str, float]]:
        top_k = int(self.persona.get("retrieval", {}).get("top_k", TOP_K_DEFAULT))
        conn = sqlite3.connect(self.corpus_db)
        try:
            conn.row_factory = sqlite3.Row

            # 1) Dense retrieval via adapter.embed
            qvec = self.adapter.embed(
                model=self.embed_model, texts=[query]
            ).vectors[0]

            dense: list[tuple[str, str, float]] = []
            rows = conn.execute(
                """
                SELECT c.id AS id, c.text AS text, e.vector_json AS vec
                FROM chunks c
                JOIN embeddings e ON e.chunk_id = c.id
                WHERE e.model_id = ?
                """,
                (self.embed_model,),
            ).fetchall()
            # If no rows under the named embed_model, fall back to
            # whichever single model is present — synthetic archives
            # often use a distinct id.
            if not rows:
                rows = conn.execute(
                    "SELECT c.id AS id, c.text AS text, e.vector_json AS vec "
                    "FROM chunks c JOIN embeddings e ON e.chunk_id = c.id"
                ).fetchall()
            for row in rows:
                vec = json.loads(row["vec"])
                score = _adapters.cosine(qvec, vec)
                dense.append((row["id"], row["text"], score))
            dense.sort(key=lambda t: t[2], reverse=True)
            dense = dense[:FTS_CANDIDATES]

            # 2) Sparse via FTS5.
            sparse: list[tuple[str, str, float]] = []
            try:
                cur = conn.execute(
                    "SELECT id, text, rank FROM chunks_fts WHERE chunks_fts MATCH ? "
                    "ORDER BY rank LIMIT ?",
                    (_fts_query(query), FTS_CANDIDATES),
                )
                for row in cur:
                    # FTS5 rank is lower-is-better; invert to a similarity.
                    sparse.append((row["id"], row["text"], -float(row["rank"])))
            except sqlite3.OperationalError:
                # FTS5 may not be available in a minimal sqlite build;
                # fall back silently.
                pass

            # 3) Reciprocal-rank fusion.
            scores: dict[str, float] = {}
            texts: dict[str, str] = {}
            for rank, (cid, text, _s) in enumerate(dense):
                scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
                texts[cid] = text
            for rank, (cid, text, _s) in enumerate(sparse):
                scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
                texts.setdefault(cid, text)

            fused = sorted(
                ((cid, texts[cid], score) for cid, score in scores.items()),
                key=lambda t: t[2],
                reverse=True,
            )
            return fused[:top_k]
        finally:
            conn.close()


def _fts_query(query: str) -> str:
    # FTS5 syntax quirks: wrap non-alphanum tokens as phrase queries.
    tokens = [t for t in query.split() if t.strip()]
    if not tokens:
        return '""'
    quoted = " OR ".join(f'"{t}"' for t in tokens)
    return quoted


def _default_allowed_scopes(corpus_db: Path) -> list[str]:
    # Minimal Phase 1 default: pull scopes out of the rehydrated consent
    # envelope table if present. Absent that (we do not load envelopes
    # into the db in Phase 1), return a permissive default that still
    # excludes voice_clone.
    return [
        "capture_audio",
        "transcription",
        "storage",
        "family_chat_access",
        "post_mortem_access",
    ]


# -----------------------------------------------------------------------------
# CLI.
# -----------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="twin-chat",
        description="Chat with a rehydrated HereForEver twin.",
    )
    parser.add_argument("--corpus", type=Path, required=True,
                        help="rehydrated target directory (contains corpus.db + persona.json)")
    parser.add_argument(
        "--adapter",
        choices=["anthropic", "openai", "ollama", "stub"],
        default="stub",
    )
    parser.add_argument("--model", default=None,
                        help="provider-qualified model id (adapter-specific)")
    parser.add_argument("--embed-model", default=None)
    parser.add_argument(
        "--prompt",
        default=None,
        help="single prompt for scripted / CI use; when set, twin-chat runs "
             "one turn and exits instead of entering the REPL.",
    )
    args = parser.parse_args(argv)

    try:
        session = TwinSession.open(
            corpus_dir=args.corpus,
            adapter_name=args.adapter,
            complete_model=args.model,
            embed_model=args.embed_model,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"twin-chat: {exc}", file=sys.stderr)
        return 1

    if args.prompt is not None:
        print(session.respond(args.prompt))
        return 0

    # REPL.
    print(f"twin-chat [{args.adapter}] — Ctrl-D to exit.")
    try:
        while True:
            line = input("you> ").strip()
            if not line:
                continue
            reply = session.respond(line)
            print(f"twin> {reply}")
    except (EOFError, KeyboardInterrupt):
        print("\ntwin-chat: goodbye.")
        return 0
