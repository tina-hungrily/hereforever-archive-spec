# Schemas

Canonical, normative JSON Schemas for every JSON object in a HereForEver
archive. These files are the **source of truth**. Implementations in any
language MUST generate from these, never the reverse.

| File                                 | Purpose                                              |
| ------------------------------------ | ---------------------------------------------------- |
| `manifest.schema.json`               | Per-subject manifest with Merkle root.               |
| `response.schema.json`               | Captured response (audio + transcript).              |
| `chunk.schema.json`                  | Derived retrieval chunk.                             |
| `consent-envelope.schema.json`       | Subject consent record. References `signature`.      |
| `cryptoshred-audit.schema.json`      | Public audit-log entry for shred events.             |
| `signature.schema.json`              | Single signature object. Used by envelope and audit. |

See `SPEC.md` §5 for normative field-by-field semantics.
