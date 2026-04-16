# Tools

Standalone scripts that operate on a HereForEver archive. Each tool is
self-contained, has no HereForEver-only dependencies, and runs against
any conforming archive.

| Tool                            | Purpose                                                  | Status |
| ------------------------------- | -------------------------------------------------------- | ------ |
| `verify-archive/`               | Recompute Merkle tree; verify consent signatures.        | Phase 1 — shipped |
| `rehydrate-corpus/`             | Load archive into SQLite (default) or Postgres + pgvector + object store. | Phase 1 — shipped |
| `twin-chat/`                    | Minimal chat REPL backed by retrieval + an adapter.      | Phase 1 — shipped |
| `cryptoshred/`                  | Dry-run + verify cryptoshred trigger paths (audit-log-only in Phase 1). | Phase 1 — shipped |

Each tool has its own README that documents the CLI and the exact
operational contract.

## Install + run

```bash
# One-time — installs cryptography + jsonschema.
pip install -e tools/[test]

# Verify an archive.
python tools/verify-archive path/to/subject/

# Rehydrate into a target directory (SQLite by default).
python tools/rehydrate-corpus --archive path/to/subject/ --target ./corpus/

# Chat with the rehydrated twin (stub adapter by default).
cp path/to/subject/persona.json ./corpus/
python tools/twin-chat --corpus ./corpus/ --adapter stub --prompt "..."

# Cryptoshred dry-run (produces the audit entry but writes nothing).
export HEREFOREVER_ATTESTATION_PRIVATE_KEY=./att-priv.pem
python tools/cryptoshred run --archive path/to/subject/ --trigger family_revocation --dry-run
```

## Directory layout

- Each tool directory contains `__main__.py` (CLI wiring) + `core.py`
  (logic). Python's directory-as-script runner invokes `__main__.py`
  when you run `python tools/<name>`.
- `_common/` holds shared code: Merkle, RFC-8785 canonical JSON, Ed25519
  signatures, adapter loader + fallback stub, chunker, refusal rules,
  and the pytest fixture builder.
- `tests/` runs with `pytest` and exercises every tool against a tiny
  synthetic archive that the fixture stands up at a tmpdir.

## Phase 1 operational notes

- `rehydrate-corpus` defaults to **SQLite** at `<target>/corpus.db`.
  Pass `--postgres <conn>` to switch to Postgres + pgvector (requires
  the optional `psycopg` dep — `pip install -e 'tools/[postgres]'`).
- `cryptoshred run` in Phase 1 writes + signs the audit entry and flips
  `manifest.cryptoshred_status`. It does **not** call into a real HSM
  or destroy KEK material — that is Phase 2 work. The behavior is
  intentional, documented, and marked in the audit entry's
  `extensions.phase` field.
- `twin-chat` falls back to an in-tree deterministic stub adapter when
  the `adapters/` sibling package (HER-11) is not yet populated. Real
  Anthropic / OpenAI / Ollama adapters will pick up automatically once
  they exist in `../adapters/<name>/adapter.py`.
