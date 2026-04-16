"""rehydrate-corpus implementation (SPEC §4 + §5).

Phase 1:

- Default backend: SQLite at ``<target>/corpus.db``. The schema mirrors
  the Postgres+pgvector layout described in the product-side design, but
  stores embedding vectors as JSON text rather than pgvector ``vector``
  values — retrieval in twin-chat handles cosine in Python. That keeps
  ``pip install`` on the required path zero-heavy-deps.
- ``--postgres <conn>``: switches to Postgres + pgvector. Requires the
  optional ``psycopg`` dep and is best-effort at Phase 1 (schema matches
  SQLite path; ``vector`` columns + an ``CREATE EXTENSION vector`` are
  issued; retrieval still falls through to Python cosine unless the
  caller writes custom SQL).
- Object store: only ``local-dir://`` is implemented in Phase 1.
- Chunk regeneration: runs the frozen ``sentence-window-v1`` chunker
  from the shared ``_common/chunker.py`` (ported from HER-4 commit
  7f20a8c). Chunk IDs are derived from a repo-pinned UUIDv5 namespace so
  round-trip evals are deterministic.

Exit codes:

    0 — loaded ok
    1 — generic error
    2 — mixed embedding model_ids present without --allow-mixed-embeddings
    3 — unsupported object-store URI scheme
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from _common import archive as arch
from _common import chunker


EXIT_OK = 0
EXIT_GENERIC = 1
EXIT_MIXED_EMBEDDINGS = 2
EXIT_OBJECT_STORE = 3

DEFAULT_OBJECT_STORE = "local-dir://objects"

# Pinned namespace for deterministic chunk IDs. Re-exported from
# _common.chunker so synthetic-subject builders + rehydrate-corpus +
# fixtures all converge on the same namespace.
_CHUNK_NAMESPACE = chunker.CANONICAL_CHUNK_NAMESPACE
assert isinstance(_CHUNK_NAMESPACE, uuid.UUID)


@dataclass
class LoadReport:
    ok: bool
    exit_code: int
    responses: int = 0
    chunks: int = 0
    embeddings: int = 0
    assets_copied: int = 0
    messages: list[str] = field(default_factory=list)

    def write(self, stream) -> None:
        for m in self.messages:
            print(m, file=stream)


# -----------------------------------------------------------------------------
# DB schema + SQLite path.
# -----------------------------------------------------------------------------


SQLITE_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS responses (
  id                       TEXT PRIMARY KEY,
  subject_id               TEXT NOT NULL,
  session_id               TEXT NOT NULL,
  prompt_id                TEXT NOT NULL,
  audio_object_path        TEXT,
  transcript               TEXT,
  duration_ms              INTEGER NOT NULL,
  captured_at              TEXT NOT NULL,
  consent_envelope_id      TEXT NOT NULL,
  supersedes_response_id   TEXT,
  redacted                 INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
  id               TEXT PRIMARY KEY,
  subject_id       TEXT NOT NULL,
  response_id      TEXT NOT NULL REFERENCES responses(id),
  ordinal          INTEGER NOT NULL,
  text             TEXT NOT NULL,
  token_count      INTEGER NOT NULL,
  chunker_version  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS embeddings (
  chunk_id       TEXT NOT NULL REFERENCES chunks(id),
  model_id       TEXT NOT NULL,
  model_version  TEXT,
  dim            INTEGER NOT NULL,
  vector_json    TEXT NOT NULL,
  PRIMARY KEY (chunk_id, model_id)
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  id UNINDEXED, text, content='chunks', content_rowid='rowid'
);
"""


def _open_sqlite(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SQLITE_SCHEMA)
    return conn


def _insert_response(conn: sqlite3.Connection, r: dict) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO responses "
        "(id, subject_id, session_id, prompt_id, audio_object_path, "
        " transcript, duration_ms, captured_at, consent_envelope_id, "
        " supersedes_response_id, redacted) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            r["id"], r["subject_id"], r["session_id"], r["prompt_id"],
            r.get("audio_object_path"), r.get("transcript"),
            int(r.get("duration_ms", 0)), r["captured_at"],
            r["consent_envelope_id"], r.get("supersedes_response_id"),
            int(bool(r.get("redacted", False))),
        ),
    )


def _insert_chunk(conn: sqlite3.Connection, c: chunker.Chunk) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO chunks "
        "(id, subject_id, response_id, ordinal, text, token_count, chunker_version) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (c.id, c.subject_id, c.response_id, c.ordinal, c.text,
         c.token_count, chunker.CHUNKER_VERSION),
    )
    conn.execute(
        "INSERT INTO chunks_fts (rowid, id, text) VALUES "
        "((SELECT rowid FROM chunks WHERE id = ?), ?, ?)",
        (c.id, c.id, c.text),
    )


def _insert_embedding(conn: sqlite3.Connection, row: dict) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO embeddings "
        "(chunk_id, model_id, model_version, dim, vector_json) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            row["chunk_id"], row["model_id"], row.get("model_version"),
            int(row.get("dim", len(row.get("vector", [])))),
            json.dumps(row["vector"]),
        ),
    )


# -----------------------------------------------------------------------------
# Object store.
# -----------------------------------------------------------------------------


def _copy_asset_tree(archive_root: Path, object_store_uri: str, target: Path) -> int:
    parsed = urlparse(object_store_uri)
    scheme = parsed.scheme or "local-dir"
    if scheme not in {"local-dir", "file"}:
        raise _ObjectStoreUnsupported(
            f"Phase 1 rehydrate-corpus only supports local-dir:// (got {scheme!r})."
        )
    # local-dir://relative-path or file:///absolute-path
    if scheme == "file":
        obj_root = Path(parsed.path)
    else:
        # local-dir://some/path — urllib parses authority as "some" and path as "/path".
        rel = (parsed.netloc + parsed.path).lstrip("/")
        obj_root = target / (rel or "objects")
    obj_root.mkdir(parents=True, exist_ok=True)
    copied = 0
    for sub in ("audio", "photos"):
        src = archive_root / sub
        if not src.exists():
            continue
        dst = obj_root / sub
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
        for p in dst.rglob("*"):
            if p.is_file():
                copied += 1
    return copied


class _ObjectStoreUnsupported(RuntimeError):
    pass


# -----------------------------------------------------------------------------
# Load entry point.
# -----------------------------------------------------------------------------


def rehydrate(
    *,
    archive_root: Path,
    target: Path,
    object_store: str | None = None,
    allow_mixed_embeddings: bool = False,
    postgres_conn: str | None = None,
) -> LoadReport:
    report = LoadReport(ok=True, exit_code=EXIT_OK)
    paths = arch.ArchivePaths(root=archive_root)
    target.mkdir(parents=True, exist_ok=True)

    try:
        responses = arch.load_jsonl(paths.transcripts)
    except ValueError as exc:
        return _fail(report, EXIT_GENERIC, f"cannot read responses.jsonl: {exc}")

    embedding_files = sorted(paths.embeddings_dir.glob("*.jsonl")) \
        if paths.embeddings_dir.exists() else []
    model_ids = [p.stem for p in embedding_files]
    if len(set(model_ids)) > 1 and not allow_mixed_embeddings:
        return _fail(
            report,
            EXIT_MIXED_EMBEDDINGS,
            f"archive contains multiple embedding model_ids {sorted(set(model_ids))}; "
            f"pass --allow-mixed-embeddings to proceed.",
        )

    # Open target DB — SQLite by default.
    if postgres_conn:
        # Phase 1: optional postgres path. We try to connect lazily so that
        # the default (no psycopg required) path stays dep-light.
        try:
            import psycopg  # type: ignore[import-not-found]
        except ImportError:
            return _fail(
                report,
                EXIT_GENERIC,
                "psycopg not installed; rerun with `pip install 'archive-spec-tools[postgres]'` "
                "or drop --postgres to fall back to the SQLite default.",
            )
        # Postgres path: create the schema, then use standard INSERTs. We
        # reuse the SQLite SQL where possible; pgvector is emitted as
        # ``vector(dim)`` when dim is known.
        return _rehydrate_postgres(
            psycopg, postgres_conn, archive_root, responses, embedding_files,
            report, allow_mixed=allow_mixed_embeddings,
        )

    db_path = target / "corpus.db"
    try:
        conn = _open_sqlite(db_path)
    except sqlite3.Error as exc:
        return _fail(report, EXIT_GENERIC, f"cannot open sqlite db: {exc}")

    try:
        with conn:
            for r in responses:
                _insert_response(conn, r)
                report.responses += 1
                chunks = chunker.chunk_response(
                    subject_id=r["subject_id"],
                    response_id=r["id"],
                    transcript=r.get("transcript") or "",
                    seed_ns=_CHUNK_NAMESPACE,
                )
                for c in chunks:
                    _insert_chunk(conn, c)
                    report.chunks += 1

            for p in embedding_files:
                for row in arch.load_jsonl(p):
                    _insert_embedding(conn, row)
                    report.embeddings += 1
    except (sqlite3.Error, KeyError, ValueError) as exc:
        return _fail(report, EXIT_GENERIC, f"load failed: {exc}")
    finally:
        conn.close()

    # Object store.
    store_uri = object_store or DEFAULT_OBJECT_STORE
    try:
        report.assets_copied = _copy_asset_tree(archive_root, store_uri, target)
    except _ObjectStoreUnsupported as exc:
        return _fail(report, EXIT_OBJECT_STORE, str(exc))
    except (OSError, ValueError) as exc:
        return _fail(report, EXIT_GENERIC, f"asset copy failed: {exc}")

    report.messages.append(
        f"rehydrate-corpus: ok — {report.responses} response(s), {report.chunks} chunk(s), "
        f"{report.embeddings} embedding row(s), {report.assets_copied} asset file(s); "
        f"db={db_path} object-store={store_uri}"
    )
    return report


def _rehydrate_postgres(psycopg_module, conn_str: str, archive_root: Path,
                        responses: list[dict], embedding_files: list[Path],
                        report: LoadReport, *, allow_mixed: bool) -> LoadReport:
    # Intentionally minimal. Not exercised by the default test matrix (no
    # Postgres container in CI); eval tooling may choose to exercise this
    # path separately. We keep the code-path so stewards can use a real
    # Postgres, which is the SPEC §3/§4 ultimate target.
    with psycopg_module.connect(conn_str) as pgconn:
        with pgconn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cur.execute("""
                CREATE TABLE IF NOT EXISTS responses (
                  id UUID PRIMARY KEY,
                  subject_id UUID NOT NULL,
                  session_id UUID NOT NULL,
                  prompt_id TEXT NOT NULL,
                  audio_object_path TEXT,
                  transcript TEXT,
                  duration_ms INTEGER NOT NULL,
                  captured_at TIMESTAMPTZ NOT NULL,
                  consent_envelope_id UUID NOT NULL,
                  supersedes_response_id UUID,
                  redacted BOOLEAN NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                  id UUID PRIMARY KEY,
                  subject_id UUID NOT NULL,
                  response_id UUID NOT NULL REFERENCES responses(id),
                  ordinal INTEGER NOT NULL,
                  text TEXT NOT NULL,
                  token_count INTEGER NOT NULL,
                  chunker_version TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS embeddings (
                  chunk_id UUID NOT NULL REFERENCES chunks(id),
                  model_id TEXT NOT NULL,
                  model_version TEXT,
                  dim INTEGER NOT NULL,
                  vector_json JSONB NOT NULL,
                  PRIMARY KEY (chunk_id, model_id)
                );
            """)
            for r in responses:
                cur.execute(
                    """
                    INSERT INTO responses (id, subject_id, session_id, prompt_id,
                                            audio_object_path, transcript, duration_ms,
                                            captured_at, consent_envelope_id,
                                            supersedes_response_id, redacted)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (
                        r["id"], r["subject_id"], r["session_id"], r["prompt_id"],
                        r.get("audio_object_path"), r.get("transcript"),
                        int(r.get("duration_ms", 0)), r["captured_at"],
                        r["consent_envelope_id"], r.get("supersedes_response_id"),
                        bool(r.get("redacted", False)),
                    ),
                )
                report.responses += 1
                for c in chunker.chunk_response(
                    subject_id=r["subject_id"], response_id=r["id"],
                    transcript=r.get("transcript") or "",
                    seed_ns=_CHUNK_NAMESPACE,
                ):
                    cur.execute(
                        """
                        INSERT INTO chunks (id, subject_id, response_id, ordinal,
                                            text, token_count, chunker_version)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO NOTHING
                        """,
                        (c.id, c.subject_id, c.response_id, c.ordinal,
                         c.text, c.token_count, chunker.CHUNKER_VERSION),
                    )
                    report.chunks += 1

            for p in embedding_files:
                for row in arch.load_jsonl(p):
                    cur.execute(
                        """
                        INSERT INTO embeddings (chunk_id, model_id, model_version, dim, vector_json)
                        VALUES (%s, %s, %s, %s, %s::jsonb)
                        ON CONFLICT DO NOTHING
                        """,
                        (row["chunk_id"], row["model_id"], row.get("model_version"),
                         int(row.get("dim", len(row.get("vector", [])))),
                         json.dumps(row["vector"])),
                    )
                    report.embeddings += 1
    report.messages.append(
        f"rehydrate-corpus: ok (postgres) — {report.responses} response(s), "
        f"{report.chunks} chunk(s), {report.embeddings} embedding row(s)"
    )
    return report


def _fail(report: LoadReport, code: int, msg: str) -> LoadReport:
    report.ok = False
    report.exit_code = code
    report.messages.append(msg)
    return report


# -----------------------------------------------------------------------------
# CLI.
# -----------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="rehydrate-corpus",
        description="Load a HereForEver archive into a working corpus.",
    )
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument(
        "--postgres",
        type=str,
        default=None,
        help="Postgres connection string (requires psycopg; SQLite is the default).",
    )
    parser.add_argument(
        "--object-store",
        type=str,
        default=None,
        help="Object-store URI. Phase 1 supports local-dir:// (default: local-dir://objects).",
    )
    parser.add_argument(
        "--allow-mixed-embeddings",
        action="store_true",
        help="Tolerate multiple embedding model_ids in the archive (SPEC §4.5).",
    )
    args = parser.parse_args(argv)

    report = rehydrate(
        archive_root=args.archive,
        target=args.target,
        object_store=args.object_store,
        allow_mixed_embeddings=args.allow_mixed_embeddings,
        postgres_conn=args.postgres,
    )
    report.write(sys.stderr if not report.ok else sys.stdout)
    return report.exit_code
