# tools/rehydrate-corpus

**Status:** Phase 1 — shipped.

## Purpose

Load a HereForEver archive into a working corpus a steward can chat
against:

- **SQLite (default)** at `<target>/corpus.db` with chunks + embedding
  vectors stored as JSON (retrieval in `twin-chat` runs cosine in
  Python). Zero heavy deps, runs on a laptop.
- **Postgres + pgvector** when `--postgres` is passed. Requires the
  optional `psycopg` dep (`pip install -e 'tools/[postgres]'`); issues
  `CREATE EXTENSION vector` and mirrors the SQLite schema with `UUID` +
  `JSONB` columns.
- Re-derives chunks from `transcripts/responses.jsonl` using the frozen
  chunker (`sentence-window-v1`); chunk IDs are deterministic UUIDv5
  derived from `(response_id, ordinal)` under a repo-pinned namespace so
  round-trip evals are reproducible.
- Re-reads embeddings from `embeddings/<model-id>.jsonl`; refuses mixed
  `model_id` without `--allow-mixed-embeddings` per `SPEC.md` §4.5.
- Object store: **Phase 1 supports `local-dir://` only** (copies
  `audio/` and `photos/` under `<target>/<relative-path>/`). Other URI
  schemes (`s3://`, `minio://`) return a clear "not implemented" error
  and a non-zero exit code.

## Usage

```bash
rehydrate-corpus \
  --archive <archive-root> \
  --target <target-dir> \
  [--postgres <conn-str>] \
  [--object-store <uri>] \
  [--allow-mixed-embeddings]
```

`--allow-mixed-embeddings` is required if the archive contains rows
under multiple `model_id` values. Default behavior refuses, loudly.

## Exit codes

| Code | Meaning                                                              |
| ---- | -------------------------------------------------------------------- |
| `0`  | Loaded ok.                                                           |
| `1`  | Other error (I/O, malformed JSON, missing files, psycopg not installed). |
| `2`  | Mixed embedding `model_id`s present without `--allow-mixed-embeddings`. |
| `3`  | Unsupported object-store URI scheme for Phase 1.                     |
