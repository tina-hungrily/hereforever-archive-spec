# Tools

Standalone scripts that operate on a HereForEver archive. Each tool is
self-contained, has no HereForEver-only dependencies, and runs against
any conforming archive.

| Tool                            | Purpose                                                  | Status |
| ------------------------------- | -------------------------------------------------------- | ------ |
| `verify-archive/`               | Recompute Merkle tree; verify consent signatures.        | Phase 1 — implementation pending |
| `rehydrate-corpus/`             | Load archive into Postgres + pgvector + object store.    | Phase 1 — implementation pending |
| `twin-chat/`                    | Minimal chat REPL backed by retrieval + an adapter.      | Phase 1 — implementation pending |
| `cryptoshred/`                  | Dry-run + verify cryptoshred trigger paths.              | Phase 1 — implementation pending |

Each tool has its own README that documents the CLI and the exact
operational contract. Implementations land in follow-up commits in this
repo.
