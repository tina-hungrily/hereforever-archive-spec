# HereForEver Archive Format Specification

**Version:** `v1.0.0-draft.1` (Phase 1 — pre-tag)
**Status:** Draft. Phase 1 sections (§1–§10, §13) are normative. §11 and §12 are
structural placeholders pending Phase 2.
**Audience:** any competent engineer in the next ≥80 years who must rebuild a
HereForEver subject's chat twin from an archive on disk.

The key words **MUST**, **MUST NOT**, **REQUIRED**, **SHALL**, **SHALL NOT**,
**SHOULD**, **SHOULD NOT**, **RECOMMENDED**, **MAY**, and **OPTIONAL** in this
document are to be interpreted as described in [RFC 2119].

[RFC 2119]: https://datatracker.ietf.org/doc/html/rfc2119

---

## 1. Scope & non-goals

### 1.1 What this format guarantees

A HereForEver archive that conforms to this specification:

1. **Is self-describing.** The on-disk layout, every file format, and every JSON
   object schema is documented in this repository. No external documentation,
   credentials, or HereForEver-only tooling is required to read the archive.
2. **Is verifiable.** A SHA-256 Merkle tree over every file in the archive
   commits the archive to a single root hash recorded in `manifest.json`. Any
   reader can recompute the tree and detect a single-bit change.
3. **Is consent-traceable.** Every captured response is bound to a signed
   consent envelope. Consent signatures are verifiable with public keys checked
   into the archive.
4. **Is rebuildable.** Given the archive plus the rebuild scripts in `tools/`
   and any one of the reference LLM adapters in `adapters/`, an engineer can
   rehydrate the corpus into a database and stand up a chat twin.
5. **Is forward-compatible for ≥50 years.** Readers MUST tolerate unknown
   fields. Field removals are forbidden inside the deprecation window. See §2.
6. **Is honestly shred-able.** Cryptoshredding destroys the per-subject KEK in
   all regions; the audit log of that destruction is signed and independently
   verifiable. See §9.

### 1.2 What this format does NOT guarantee

1. **Subjective fidelity.** The format guarantees the data round-trips; it
   cannot guarantee a rebuilt twin "feels like the person." Fidelity is
   evaluated quantitatively in [`evals/`](./evals/) and qualitatively by
   families.
2. **Legal authority for steward hand-off.** The data shape and key handover
   are specified here (§11, Phase 2). The legal instrument that grants steward
   authority is HereForEver counsel's responsibility and is referenced
   externally.
3. **The choice of LLM provider.** Adapters are pluggable. A v1.0 archive does
   not pin a particular model; it pins the *shape* of the model interface
   (§10).
4. **Eternal cost-zero operation.** Running a twin requires compute and a model
   API. The format ensures the *archive* is not the bottleneck; downstream
   compute economics are out of scope.

---

## 2. Versioning rules

### 2.1 Schema version stamping

Every archive `manifest.json` MUST include a `schema_version` field of the form
`MAJOR.MINOR.PATCH` (semver). Every JSON object stored in the archive
(consent envelopes, responses, chunks, embeddings, cryptoshred audit entries)
MUST include a `schema_version` field stamping the version of *its own*
schema.

### 2.2 Reader rules

- Readers **MUST** tolerate unknown fields anywhere in any JSON object. A
  reader that sees a field it does not recognize MUST NOT error; it MUST
  preserve the field on round-trip if it rewrites the object.
- Readers **MUST** reject an archive whose `manifest.json` declares a
  `schema_version` whose `MAJOR` is greater than the reader's known maximum,
  with a clear error message naming the unsupported version. (No silent
  best-effort behavior on a major-version gap.)
- Readers **SHOULD** warn — but **MUST NOT** error — on a `MINOR` version
  ahead of their own, provided the `MAJOR` matches.

### 2.3 Writer rules

- Writers **MUST** stamp `schema_version` on every object they write.
- Writers **MUST NOT** remove a field that is in the current `MAJOR` schema
  inside the deprecation window (§2.4).
- Writers **MAY** add new fields in the same `MAJOR` provided they are
  optional (i.e., a reader that does not know the field can still produce a
  faithful twin without it).

### 2.4 Deprecation window — normative

| Event                                                    | Minimum lead time |
| -------------------------------------------------------- | ----------------- |
| Marking a field deprecated (announce-only)               | 0 years           |
| Removing a deprecated field from new writes (writer ban) | ≥ 25 years        |
| Hard-removing a field from the schema (reader ban)       | ≥ 50 years        |
| Major version bump that breaks `v1.0` archives           | NEVER unless a bidirectional transformer ships the same tag |

The 50-year reader-ban floor is calibrated to the 80-year endowment horizon
(see [HER-6](https://example.invalid/HER/issues/HER-6) plan §2.3, internal),
giving a generation of safety margin between deprecation and the end of any
endowed archive's funded lifetime.

### 2.5 Schema-version source of truth

The schemas in [`schema/`](./schema/) are the canonical, normative source.
Implementations in any language (TypeScript, Python, Go, Rust, ...) MUST
generate from these files, never the reverse.

---

## 3. Directory layout

A HereForEver archive is a directory tree rooted at one directory per subject.
The exact paths are normative (capitalization, hyphenation included).

```
<subject-pseudonymous-id>/
├── manifest.json                    # §6 — Merkle root + per-file leaves
├── persona.json                     # subject persona prompt + retrieval config
├── audio/
│   ├── master/
│   │   └── <response-id>.flac       # FLAC mono 24 kHz 16-bit (§4.1)
│   └── stream/
│       └── <response-id>.opus       # Opus 32 kbps derivative (§4.1)
├── transcripts/
│   └── responses.jsonl              # one Response object per line (§4.2)
├── photos/
│   ├── original/
│   │   └── <photo-id>.<ext>         # HEIC/PNG/JPEG (§4.3)
│   └── derived/
│       └── <photo-id>.jpg           # standardized JPEG derivative (§4.3)
├── consent/
│   ├── envelopes.jsonl              # one ConsentEnvelope per line (§4.4)
│   └── signatures/
│       └── <envelope-id>.sig        # detached signature, raw bytes (§7)
├── embeddings/
│   └── <model-id>.jsonl             # one EmbeddingRow per line (§4.5)
├── keys/
│   ├── consent-pubkey.pem           # subject's consent-signing public key (§7)
│   └── README.md                    # which keys live here, and why
└── cryptoshred-log.jsonl            # append-only signed audit log (§9)
```

### 3.1 Naming rules

- All directory names are **lowercase ASCII**.
- All file names are **lowercase ASCII** except where extensions force
  otherwise (e.g., `.HEIC` is acceptable in `original/` if the source camera
  produced uppercase).
- Identifiers (`<subject-pseudonymous-id>`, `<response-id>`, `<photo-id>`,
  `<envelope-id>`, `<model-id>`) are UUIDv4 strings unless explicitly noted.
  `<model-id>` is a provider-qualified slug, e.g., `anthropic--claude-sonnet-4-6`
  (`/` replaced with `--` for filesystem safety).

### 3.2 Per-subject isolation

Each subject MUST be a self-contained directory. Cross-subject references in
JSON objects are forbidden in v1.0 (this prevents accidental cross-subject
leakage during cryptoshred). Cryptoshredding is per-subject (§9).

---

## 4. Per-asset formats

### 4.1 Audio

**Master (`audio/master/<response-id>.flac`)** — FLAC, mono, 24 kHz sample
rate, 16-bit. Lossless. This is the canonical recording. A mono channel is
required so that families inherit consistent audio characteristics regardless
of capture device.

**Streaming derivative (`audio/stream/<response-id>.opus`)** — Opus, 32 kbps,
mono. Generated from the master via the procedure documented in
[`tools/rehydrate-corpus/README.md`](./tools/rehydrate-corpus/README.md).
A reader **MAY** discard the streaming derivative and regenerate it from the
master without violating manifest integrity (see §6.3 on derivative leaves).

### 4.2 Transcripts

`transcripts/responses.jsonl` — UTF-8, one Response object per line. Each line
MUST conform to [`schema/response.schema.json`](./schema/response.schema.json).
JSONL (newline-delimited JSON) is chosen over a single JSON array so that
streaming readers can process arbitrarily large transcript files without
loading them into memory, and so that append-only writes are trivial.

### 4.3 Photos

**Originals (`photos/original/<photo-id>.<ext>`)** — Whatever the source
camera produced (HEIC, PNG, JPEG). Preserved bit-for-bit.

**Derivatives (`photos/derived/<photo-id>.jpg`)** — Standardized JPEG, sRGB,
maximum dimension 4096 px, quality 90. Generated by tooling. Like audio
streaming derivatives, derivatives MAY be regenerated.

### 4.4 Consent envelopes

`consent/envelopes.jsonl` — UTF-8, one ConsentEnvelope per line. Each line
MUST conform to
[`schema/consent-envelope.schema.json`](./schema/consent-envelope.schema.json).

Detached Ed25519 signatures live at `consent/signatures/<envelope-id>.sig` as
raw 64-byte signature blobs. The signature is computed over the canonical-JSON
serialization (RFC 8785) of the envelope. See §7.

### 4.5 Embeddings

`embeddings/<model-id>.jsonl` — UTF-8, one EmbeddingRow per line:

```json
{
  "schema_version": "1.0.0",
  "chunk_id": "<uuid>",
  "response_id": "<uuid>",
  "model_id": "<provider-qualified>",
  "model_version": "<provider-version-or-null>",
  "dim": 1536,
  "vector": [/* dim floats */]
}
```

A separate file per `model-id` allows readers to choose which model's
embeddings to load without parsing irrelevant rows. Mixing model IDs in a
single file is forbidden.

### 4.6 Manifest

`manifest.json` — exactly one per subject. See §6.

---

## 5. Schema definitions

The following schemas are normative. Each lives as a JSON Schema file in
[`schema/`](./schema/). The product monorepo's TypeScript types
(`packages/schema/src/*.ts`) are *generated from* these files; this repo
is the source of truth.

### 5.1 Subject manifest

[`schema/manifest.schema.json`](./schema/manifest.schema.json)

Fields:

| Field             | Type     | Notes                                                                      |
| ----------------- | -------- | -------------------------------------------------------------------------- |
| `schema_version`  | string   | Semver of the manifest schema. v1.0 = `"1.0.0"`.                           |
| `subject_id`      | string   | Pseudonymous UUIDv4. **Never** a real-name handle.                         |
| `created_at`      | string   | RFC 3339 timestamp.                                                        |
| `merkle_root`     | string   | Hex-encoded 32-byte SHA-256 Merkle root over all archive files (§6).       |
| `merkle_height`   | integer  | Tree height; readers reconstruct the tree from `leaves`.                   |
| `leaves`          | array    | Array of `{path, sha256, regenerable}` (§6.3).                             |
| `persona_ref`     | string   | Path to `persona.json`, relative to the subject root.                      |
| `consent_pubkey`  | string   | Hex-encoded 32-byte Ed25519 public key (also at `keys/consent-pubkey.pem`).|
| `cryptoshred_status` | enum  | `"intact"`, `"shredded"`. If `shredded`, decrypted content is unreadable.  |
| `extensions`      | object   | Reserved for forward-compatible writer additions. Readers MUST preserve.   |

### 5.2 Response

[`schema/response.schema.json`](./schema/response.schema.json)

Mirrors the product `Response` type:

| Field                  | Type     | Notes                                                              |
| ---------------------- | -------- | ------------------------------------------------------------------ |
| `schema_version`       | string   | `"1.0.0"`.                                                         |
| `id`                   | string   | UUIDv4.                                                            |
| `subject_id`           | string   | UUIDv4 (matches manifest).                                         |
| `session_id`           | string   | UUIDv4.                                                            |
| `prompt_id`            | string   | Internal interview prompt id (e.g., `"life.childhood.early-home"`).|
| `audio_object_path`    | string   | Path to FLAC under `audio/master/`, or null if text-only.          |
| `transcript`           | string   | UTF-8 transcript text, or null on transcription failure.           |
| `duration_ms`          | integer  | 0 if text-only.                                                    |
| `captured_at`          | string   | RFC 3339 timestamp.                                                |
| `consent_envelope_id`  | string   | UUIDv4 of the binding consent envelope (§4.4).                     |
| `supersedes_response_id` | string \| null | Redaction lineage. Null on originals.                       |
| `redacted`             | boolean  | True if this response has been superseded by a redaction.          |
| `extensions`           | object   | Reserved.                                                          |

### 5.3 Chunk

[`schema/chunk.schema.json`](./schema/chunk.schema.json)

| Field             | Type     | Notes                                                              |
| ----------------- | -------- | ------------------------------------------------------------------ |
| `schema_version`  | string   | `"1.0.0"`.                                                         |
| `id`              | string   | UUIDv4.                                                            |
| `subject_id`      | string   | UUIDv4.                                                            |
| `response_id`     | string   | UUIDv4 of source Response.                                         |
| `ordinal`         | integer  | 0-indexed position within the response.                            |
| `text`            | string   | Chunk text.                                                        |
| `token_count`     | integer  | Token count under `chunker_version`.                               |
| `chunker_version` | string   | Frozen chunking-strategy version.                                  |
| `extensions`      | object   | Reserved.                                                          |

Chunks are derived from responses and are fully regenerable. They are
included in the archive only as an optimization; a reader MAY discard
`embeddings/` and chunk derivations and rebuild them from `transcripts/`.

### 5.4 Consent envelope

[`schema/consent-envelope.schema.json`](./schema/consent-envelope.schema.json)

| Field             | Type     | Notes                                                              |
| ----------------- | -------- | ------------------------------------------------------------------ |
| `schema_version`  | string   | `"1.0.0"`.                                                         |
| `id`              | string   | UUIDv4.                                                            |
| `subject_id`      | string   | UUIDv4.                                                            |
| `kind`            | enum     | `"intake" \| "session_reaffirmation" \| "scope_update" \| "withdrawal"`. |
| `scopes`          | string[] | Subset of the canonical scope set (see schema enum).               |
| `copy_version`    | string   | Version of the consent copy the subject agreed to (counsel-pinned).|
| `signed_at`       | string   | RFC 3339 timestamp.                                                |
| `signer`          | object   | `{ display_name, method, evidence_object_path \| null }`.          |
| `supersedes_envelope_id` | string \| null | Consent-chain lineage.                                  |
| `signatures`      | array    | Array of `Signature` objects (§7.2). Length ≥ 1.                   |
| `extensions`      | object   | Reserved.                                                          |

The `signatures` field is an **array** in v1.0 (not a scalar) so that hybrid /
post-quantum replacement signatures can be added in-place without a
schema-major bump. See §7 and ADR `0005`.

### 5.5 Cryptoshred audit-log entry

[`schema/cryptoshred-audit.schema.json`](./schema/cryptoshred-audit.schema.json)

| Field             | Type     | Notes                                                              |
| ----------------- | -------- | ------------------------------------------------------------------ |
| `schema_version`  | string   | `"1.0.0"`.                                                         |
| `event_id`        | string   | UUIDv4.                                                            |
| `subject_pseudonymous_id` | string | UUIDv4. **MUST NOT** be a real-name handle.                  |
| `trigger_path`    | enum     | `"family_revocation" \| "legal_order" \| "subject_authorized_in_life"`. |
| `regions`         | string[] | List of region identifiers where KEK destruction completed.        |
| `key_fingerprints` | string[] | Hex-encoded SHA-256 fingerprints of destroyed KEKs (pre-destruction). |
| `requested_at`    | string   | RFC 3339 timestamp.                                                |
| `completed_at`    | string   | RFC 3339 timestamp.                                                |
| `signatures`      | array    | Array of `Signature` objects (§7.2). Length ≥ 1.                   |
| `extensions`      | object   | Reserved.                                                          |

Entries **MUST NOT** contain PII. The pseudonymous subject id is the only
identifier; readers cannot map it to a real person from this log alone.

---

## 6. Manifest integrity model

### 6.1 Merkle tree construction

For every file in the subject directory tree (excluding `manifest.json`
itself), compute the SHA-256 hash of the file's bytes. This is the file's
**leaf hash**.

Sort leaves by `path` (lexicographic, byte-wise). Build a binary Merkle tree:

- If the number of leaves is odd at any level, duplicate the last hash before
  pairing.
- Each parent is `SHA-256( left_child_hash || right_child_hash )` where `||`
  is byte concatenation.
- The root is recorded in `manifest.json` as `merkle_root` (hex-encoded).

The exact construction is RFC 6962 *without* the `0x00` / `0x01` domain-
separation byte prefixes, for simplicity in 80-year readability. (RFC 6962
remains a useful reference for implementers; the prefix omission is
intentional — see ADR `0006`.)

### 6.2 Verification

A reader recomputes every leaf hash, sorts, builds the tree, and compares the
root. A single-bit change anywhere in the archive changes the root.

### 6.3 Regenerable leaves

Some files are *derivative*: `audio/stream/*.opus`, `photos/derived/*.jpg`,
`embeddings/*.jsonl`, and the chunked records the rebuild scripts produce.
Each leaf entry in `manifest.json.leaves[]` MUST carry a boolean
`regenerable` flag.

`tools/verify-archive` MUST verify all leaves by default, including
regenerable ones, but MUST accept a `--allow-regenerable-mismatch` flag that
treats regenerable-leaf mismatches as warnings rather than errors. This
allows a steward who has discarded derivatives (e.g., to save storage) to
re-derive them and pass verification with the flag set.

A `manifest.json` whose root depends on a regenerable leaf does NOT compromise
durability: the canonical content (audio masters, transcripts, consent
envelopes, embeddings) is non-regenerable and committed to the same root.

### 6.4 Selective verification

Because the tree is a Merkle tree, a family or steward can verify a *subset*
of files (e.g., one specific response) by recomputing the leaf hash for that
file and the sibling-hash chain up to the root. The chain length is
`O(log n)` in the file count.

---

## 7. Signed-consent envelope format

### 7.1 Signing payload

A consent signature commits to the canonical-JSON serialization (RFC 8785) of
the consent envelope object **with the `signatures` field set to `[]`**. This
prevents signature-on-signature recursion: the signer signs the *content* of
the envelope, then the signature is appended to `signatures`.

### 7.2 The `Signature` object

```json
{
  "schema_version": "1.0.0",
  "alg": "ed25519",
  "key_id": "<hex sha256 fingerprint of public key>",
  "sig": "<base64 of raw signature bytes>",
  "signed_at": "<RFC 3339 timestamp>",
  "extensions": {}
}
```

In v1.0, the **only registered `alg` value is `"ed25519"`**. Future versions
MAY register additional values (e.g., `"ed25519+ml-dsa-65"` for hybrid
post-quantum). See ADR `0005` for the migration playbook.

### 7.3 Verification

For each entry in `signatures`:

1. Look up the public key for `key_id` in the archive's `keys/` directory.
2. Recompute the canonical JSON of the envelope with `signatures = []`.
3. Run the signature algorithm specified by `alg` on the canonical JSON +
   public key + `sig`.
4. Reject the envelope if any registered signature fails to verify. Tolerate
   *unregistered* `alg` values: a reader MUST verify every `alg` it knows and
   MAY skip — but MUST log — `alg` values it does not.

### 7.4 Why not a scalar `signature` field?

Because v1.0 ships with classical Ed25519, but the format is required to
remain readable for ≥80 years, during which post-quantum cryptanalytic
progress is plausible. Treating signatures as an extensible array means a
post-quantum migration is a writer-side change with **no schema-major bump**
required. See ADR `0005`.

---

## 8. Schema-versioning rules — worked examples

Three concrete migration scenarios that the rules in §2 must accommodate.
None of these are hypothetical — each is one we expect to encounter inside
the 80-year endowment horizon.

### 8.1 Adding an optional field (in-MAJOR)

In `v1.1` we want to add a `device_battery_pct` field to `Response` for
diagnostic context.

- `schema/response.schema.json` adds the field as optional.
- Writers running v1.1 stamp it on new responses.
- Readers running v1.0 see it as an unknown field and preserve it on
  round-trip.
- `manifest.json.schema_version` bumps to `1.1.0`.
- No deprecation event triggers; no field is removed.

### 8.2 Hybrid post-quantum signatures (in-MAJOR)

In `v1.x` we register `alg = "ed25519+ml-dsa-65"`. See ADR `0005` for the
trigger criteria.

- `schema/consent-envelope.schema.json` does not change. The `signatures`
  array already accommodates additional entries with new `alg` values.
- Writers MAY append a hybrid signature alongside the existing Ed25519
  signature. Existing archives are *re-signed* (not rewritten — the envelope
  body is unchanged) by appending entries.
- Readers running an older spec verify the Ed25519 signature and log the
  unknown `alg`. Readers running the new spec verify both.
- `manifest.json.schema_version` bumps `MINOR`.

### 8.3 Removing a deprecated field (after the window)

Suppose `device_meta.legacy_io_id` was deprecated in `v1.5` (year 2026 + 5).
The earliest a writer may stop emitting it is `v1.30` (year 2026 + 30,
satisfying the ≥25-year writer-ban floor in §2.4). The earliest a reader may
**reject** an archive containing it is `v1.55` (year 2026 + 55, satisfying
the ≥50-year reader-ban floor).

In practice this means most fields written into v1.0 archives will outlive
the company that wrote them. That is the intended posture.

---

## 9. Cryptoshredding semantics

### 9.1 Triggers

Three named triggers, normative for v1.0:

1. **`family_revocation`** — Post-life destruction request from a family
   beneficiary, executed under the consent envelope's revocation clauses
   (see [HER-2 §10.3](https://example.invalid/HER/issues/HER-2)).
2. **`legal_order`** — A binding court or regulatory order. The order itself
   is not stored in the audit log (which is public); it is referenced by
   pseudonymous case identifier in HereForEver's internal records.
3. **`subject_authorized_in_life`** — In-life early deletion authorized by
   the subject themselves, per [HER-5](https://example.invalid/HER/issues/HER-5)
   §4.3 (in-life consent flow, internal).

The legal wording governing each path is HereForEver counsel's responsibility
([HER-5](https://example.invalid/HER/issues/HER-5)). This spec defines the
**data shape** of the trigger and the resulting audit entry, not the legal
authority.

### 9.2 The shred operation

Cryptoshredding for a subject is the **destruction of the per-subject KEK in
all regions**, including HSM-backed copies and any backup snapshots.

- Each subject's data is encrypted with a unique data-encryption key (DEK).
- The DEK is wrapped by a per-subject key-encryption key (KEK).
- The KEK lives in a Cloud-HSM (or equivalent) and is replicated to all
  redundant regions.
- Once every replica of the KEK is destroyed, the wrapped DEK is
  unrecoverable — and therefore so is the encrypted corpus.

A successful shred MUST update the subject's `manifest.json.cryptoshred_status`
to `"shredded"`. The manifest, audit log, and public Merkle root remain in
place; only the encrypted content becomes unreadable.

### 9.3 The signed audit log

`cryptoshred-log.jsonl` is append-only. Each entry conforms to
[`schema/cryptoshred-audit.schema.json`](./schema/cryptoshred-audit.schema.json)
(see §5.5).

Entries are signed using the same `Signature` object format as consent
envelopes (§7.2). The signing key is HereForEver's *cryptoshred attestation
key*, distinct from per-subject consent keys. The attestation public key is
published in the spec repo at `governance/attestation-key.pem` (Phase 2 —
seeded as a placeholder pending board sign-off on the actual key).

Entries **MUST NOT** contain PII. The audit log is *public*, in the sense
that it can be inspected by any family member, court, or steward. A leak of
the audit log is not a privacy incident — the pseudonymous identifiers do
not map to real people without HereForEver's internal systems.

### 9.4 Family-runnable verification

`tools/cryptoshred/verify` (Phase 1 — implementation pending) MUST allow a
family member to:

1. Take their subject's pseudonymous id and the pre-shred public key
   fingerprint (which they retained at intake).
2. Read the public audit log.
3. Confirm an entry exists for the requested subject and trigger path.
4. Confirm the audit signature chain is valid against
   `governance/attestation-key.pem`.
5. Confirm the regional destruction list is complete.

If any check fails, the family is owed a corrective response from
HereForEver — or, post-hand-off, from the steward.

### 9.5 Decryption-failure semantics

A shredded archive's encrypted content **MUST** return a *cryptographic
failure* on attempted decryption, not a "not found" or "404." The
distinction is substantive: "not found" implies the data may exist
elsewhere; "decryption failure" attests that the data is irrecoverable from
the archive itself. Reader implementations MUST surface the difference.

---

## 10. Adapter contract for rebuild

A rebuild requires three operations: `complete` (chat completion), `embed`
(text embedding), and `judge` (LLM-as-judge for evals). Adapters in
[`adapters/`](./adapters/) implement these three operations against a
specific provider.

### 10.1 The interface

The normative interface lives at
[`adapters/INTERFACE.md`](./adapters/INTERFACE.md) (Phase 1 — to be written
alongside the first reference adapter implementation). It mirrors the
product monorepo's `LlmClient` interface (`packages/interfaces/src/llm.ts`):

```python
class Adapter:
    def complete(self, *, model: str, messages: list[Message],
                 temperature: float = 0.7,
                 max_output_tokens: int = 1024,
                 stop: list[str] | None = None) -> CompleteResult: ...

    def embed(self, *, model: str, texts: list[str]) -> EmbedResult: ...

    def judge(self, *, rubric: str, candidate: str,
              reference: str | None = None,
              context: dict | None = None) -> JudgeResult: ...
```

### 10.2 Reference adapters at v1.0

The v1.0 spec ships with **four** reference adapters:

| Adapter           | Provider                                  | Required at v1.0 |
| ----------------- | ----------------------------------------- | ---------------- |
| `anthropic/`      | Anthropic API (Claude family)             | Yes              |
| `openai/`         | OpenAI API (GPT family)                   | Yes              |
| `ollama/`         | Local OpenAI-compatible (`/v1/chat/completions`)-shape endpoint, intended for open-weights models served via Ollama or compatible | Yes |
| `stub/`           | Deterministic test stub                   | Yes (CI-only)    |

The `ollama/` open-weights adapter is required at v1.0 because both
`anthropic/` and `openai/` target private-company SaaS APIs. If both
frontier labs cease to exist or exit the conversational-AI space, a steward
must still be able to produce *some* twin from the archive alone using
locally-hosted open-weights models. See ADR `0010` for the detailed
rationale and the Ollama-class trigger criteria.

### 10.3 Eval bands

| Eval                                  | Adapter scope                    | Pass criterion |
| ------------------------------------- | -------------------------------- | -------------- |
| `evals/round-trip.yaml`               | `anthropic/` (default)           | ≤ 2% drop vs pre-archive baseline |
| `evals/provider-swap.yaml`            | `anthropic/` ↔ `openai/`         | ≤ 5% delta on fidelity suite      |
| `evals/cryptoshred-dry-run.yaml`      | `stub/` (deterministic only)     | All three triggers green          |
| `evals/open-weights-liveness.yaml`    | `ollama/`                        | Non-empty output, manifest verifies. **Excluded** from the ≤ 5% provider-swap bound. |

The open-weights adapter is required to *run*, not to match frontier
quality. A steward who must rebuild a twin in a post-frontier world will
get *some* twin — degraded but functional.

### 10.4 Adapter contract stability

The `complete / embed / judge` shape is **frozen at v1.0**. Adding new
arguments is permitted only if existing adapters remain conformant when the
new arguments are absent. Removing or renaming arguments is forbidden inside
the v1.0 deprecation window (§2.4).

---

## 11. Steward hand-off appendix

**Phase 2 — placeholder.**

This section will document, in normative terms:

- What HereForEver, Inc. transfers to a named steward at hand-off (key
  custody, attestation-key control, governance approver seat, audit-log
  signing rights).
- The data shape of the hand-off attestation (a signed object that commits
  to the transferred keys, the steward's public identity, and the effective
  date).
- The procedure a steward follows to assume the role (key import, verifying
  baseline evals, publishing the first steward-attested release).

The legal instrument that grants the steward authority is HereForEver
counsel's responsibility ([HER-5](https://example.invalid/HER/issues/HER-5))
and is *not* normative to this spec. This section will reference the
counsel-authored instrument by version and describe how to verify the
hand-off cryptographically.

Filling this section is gated on:
- HereForEver counsel engagement letter signed
  ([HER-5 plan](https://example.invalid/HER/issues/HER-5)).
- A real-subject archive existing and being eligible for steward hand-off
  (i.e., post-first-subject onboarding).

---

## 12. Decision log pointer

All one-way doors and load-bearing decisions are recorded in
[`decisions/`](./decisions/) using the ADR template at
[`decisions/0000-template.md`](./decisions/0000-template.md). New decisions
are numbered sequentially. ADRs are append-only: superseding an ADR creates
a new ADR that links to the one it supersedes; the original is never
edited beyond a one-line "Superseded by ADR-NNNN" header.

ADRs that ship with v1.0 Phase 1 scaffold:

- `0001-archive-format-v1.md` — the decision to publish a versioned archive
  format at all.
- `0002-ed25519-consent-signatures.md` — primitive choice for consent
  signatures.
- `0005-post-quantum-migration.md` — migration playbook for hybrid /
  replacement signatures.
- `0006-merkle-construction.md` — RFC-6962-without-domain-separation choice
  for Merkle tree construction.
- `0010-open-weights-adapter.md` — requirement for an open-weights adapter
  at v1.0.

---

## 13. Governance / change policy pointer

Authority over this spec, the deprecation window enforcement, the approver
set, and the steward-successor procedure is documented in
[`governance/CHANGE-POLICY.md`](./governance/CHANGE-POLICY.md).

Summary (non-normative — see the policy for normative wording):

- v1.0 approvers: HereForEver CTO and CEO. Both required for any change
  that touches `SPEC.md`, `schema/`, or `governance/`.
- At first steward hand-off (Phase 2), the steward gains a co-approver
  seat. The CTO/CEO seats are **not** removed at hand-off — they wind down
  per the policy's transition timeline.
- Successor rule: if either v1.0 approver is unavailable for >30 consecutive
  days, the HereForEver board MAY designate a replacement. The replacement
  inherits the approver seat by signing a successor attestation that is
  recorded in `governance/SUCCESSORS.md` and signed with the attestation
  key.

The full policy is normative.
