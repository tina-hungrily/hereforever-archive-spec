# tools/rehydrate-corpus

**Status:** Phase 1 — implementation pending.

## Purpose

Load a HereForEver archive into a working corpus a steward can chat
against:

- Postgres + pgvector for chunks and embeddings.
- A configurable object store for audio/photos (`s3://`, `local-dir://`,
  `minio://`).
- Re-derive chunks + embeddings using the original embedding model
  recorded per row, OR re-embed with a configured fallback model
  (logged + stamped per `SPEC.md` §4.5).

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
