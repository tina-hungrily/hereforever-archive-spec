"""Tiny synthetic-archive builder used by the tools' pytest suite.

This is **test-only**. It stands up a minimal, spec-conformant archive
at a caller-provided directory so the tools can be exercised without
pulling on HER-12's real synthetic-subject content (which is gated on
PROVENANCE + CC0 audit).

The subject produced here is obviously-synthetic (UUID-style name,
Lorem-ish transcript text) and carries no real-person data.
"""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import archive as arch
from . import canonical, chunker, merkle, signatures


@dataclass(frozen=True)
class SyntheticArchive:
    root: Path
    subject_id: str
    consent_keypair: signatures.KeyPair
    attestation_keypair: signatures.KeyPair
    response_ids: list[str]
    envelope_ids: list[str]
    embedding_model_id: str


def build_archive(
    root: Path,
    *,
    n_responses: int = 3,
    mixed_embeddings: bool = False,
) -> SyntheticArchive:
    """Create a complete, verifiable archive under ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    subject_id = str(uuid.uuid4())

    consent_kp = signatures.KeyPair.generate()
    attest_kp = signatures.KeyPair.generate()

    # Write keys/
    keys_dir = root / "keys"
    keys_dir.mkdir(parents=True, exist_ok=True)
    (keys_dir / "consent-pubkey.pem").write_bytes(
        signatures.public_key_to_pem(consent_kp.public)
    )
    (keys_dir / "README.md").write_text(
        "Contains the subject's Ed25519 consent-signing public key.\n",
        encoding="utf-8",
    )

    # Build consent envelope (intake) + signature.
    session_id = str(uuid.uuid4())
    envelope_id = str(uuid.uuid4())
    envelope_body = {
        "schema_version": "1.0.0",
        "id": envelope_id,
        "subject_id": subject_id,
        "kind": "intake",
        "scopes": [
            "capture_audio",
            "transcription",
            "storage",
            "family_chat_access",
            "post_mortem_access",
        ],
        "copy_version": "synthetic-v1",
        "signed_at": _ts(),
        "signer": {
            "display_name": "Synthetic Subject",
            "method": "typed_name",
            "evidence_object_path": None,
        },
        "supersedes_envelope_id": None,
        "signatures": [],
        "extensions": {},
    }
    envelope_signature = signatures.sign_object(envelope_body, priv=consent_kp.private)
    envelope_body["signatures"] = [envelope_signature]

    consent_dir = root / "consent"
    (consent_dir / "signatures").mkdir(parents=True, exist_ok=True)
    arch.append_jsonl(consent_dir / "envelopes.jsonl", envelope_body)
    (consent_dir / "signatures" / f"{envelope_id}.sig").write_bytes(
        base64.b64decode(envelope_signature["sig"]))

    # Transcripts + derived embeddings.
    transcripts_dir = root / "transcripts"
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    embeddings_dir = root / "embeddings"
    embeddings_dir.mkdir(parents=True, exist_ok=True)

    response_ids: list[str] = []
    model_id = "synthetic--stub-embed-v1"

    primary_jsonl = embeddings_dir / f"{model_id}.jsonl"

    for i in range(n_responses):
        rid = str(uuid.uuid4())
        response_ids.append(rid)
        transcript = _synthetic_transcript(i)
        response = {
            "schema_version": "1.0.0",
            "id": rid,
            "subject_id": subject_id,
            "session_id": session_id,
            "prompt_id": f"life.childhood.early-home-{i}",
            "audio_object_path": None,
            "transcript": transcript,
            "duration_ms": 0,
            "captured_at": _ts(),
            "consent_envelope_id": envelope_id,
            "supersedes_response_id": None,
            "redacted": False,
            "extensions": {},
        }
        arch.append_jsonl(transcripts_dir / "responses.jsonl", response)

        # Chunks + deterministic embeddings (stub: hash-derived vectors).
        # Dim matches the FallbackStubAdapter's STUB_EMBED_DIM (64) so
        # twin-chat retrieval can cosine-compare query vectors against
        # stored vectors without re-embedding.
        chunks = chunker.chunk_response(
            subject_id=subject_id,
            response_id=rid,
            transcript=transcript,
            seed_ns=uuid.UUID("a1b2c3d4-5e6f-4788-9988-aabbccddeeff"),
        )
        for c in chunks:
            vec = _stub_vector(c.text, dim=64)
            row = {
                "schema_version": "1.0.0",
                "chunk_id": c.id,
                "response_id": rid,
                "model_id": model_id,
                "model_version": None,
                "dim": 64,
                "vector": vec,
            }
            arch.append_jsonl(primary_jsonl, row)

    if mixed_embeddings:
        # Also write a second embedding file under a different model_id.
        alt_model = "synthetic--stub-embed-v2"
        alt_jsonl = embeddings_dir / f"{alt_model}.jsonl"
        # Just duplicate the first response's chunks under the alt model.
        for line in (embeddings_dir / f"{model_id}.jsonl").read_text().splitlines():
            row = json.loads(line)
            row["model_id"] = alt_model
            row["dim"] = 64
            row["vector"] = _stub_vector(row["chunk_id"], dim=64)
            arch.append_jsonl(alt_jsonl, row)

    # Persona.
    persona = {
        "schema_version": "1.0.0",
        "subject_id": subject_id,
        "display_name": "Synthetic Subject",
        "voice_summary": "plainspoken, warm, brief",
        "system_prompt": (
            "You speak as a synthetic test subject. Stay in declared scopes. "
            "Do not give medical, legal, or financial advice."
        ),
        "retrieval": {"top_k": 4},
    }
    (root / "persona.json").write_text(
        json.dumps(persona, indent=2) + "\n", encoding="utf-8"
    )

    # Cryptoshred log placeholder (empty file — still a leaf).
    (root / "cryptoshred-log.jsonl").write_text("", encoding="utf-8")

    # Manifest — build the Merkle tree over every file except manifest.json.
    paths = arch.ArchivePaths(root=root)
    leaves_data: list[dict] = []
    merkle_leaves: list[merkle.Leaf] = []
    for f in sorted(arch.iter_leaf_files(paths), key=lambda p: p.as_posix()):
        rel = f.resolve().relative_to(root.resolve()).as_posix()
        digest = merkle.hash_file(str(f))
        regenerable = _is_regenerable(rel)
        leaves_data.append(
            {"path": rel, "sha256": digest.hex(), "regenerable": regenerable}
        )
        merkle_leaves.append(merkle.Leaf(path=rel, sha256=digest))

    result = merkle.build_root(merkle_leaves)

    manifest = {
        "schema_version": "1.0.0",
        "subject_id": subject_id,
        "created_at": _ts(),
        "merkle_root": result.root.hex(),
        "merkle_height": result.height,
        "leaves": leaves_data,
        "persona_ref": "persona.json",
        "consent_pubkey": signatures.public_key_hex(consent_kp.public),
        "cryptoshred_status": "intact",
        "extensions": {},
    }
    arch.write_manifest(paths, manifest)

    return SyntheticArchive(
        root=root,
        subject_id=subject_id,
        consent_keypair=consent_kp,
        attestation_keypair=attest_kp,
        response_ids=response_ids,
        envelope_ids=[envelope_id],
        embedding_model_id=model_id,
    )


def _is_regenerable(path: str) -> bool:
    return (
        path.startswith("audio/stream/")
        or path.startswith("photos/derived/")
        or path.startswith("embeddings/")
    )


def _synthetic_transcript(index: int) -> str:
    sentences = [
        f"This is synthetic sentence {index}-A describing a toy childhood memory.",
        f"Another synthetic sentence {index}-B about a summer holiday.",
        f"Sentence {index}-C — the dog was a retriever named Biscuit.",
        f"Sentence {index}-D — we always had the same breakfast on Sundays.",
        f"Sentence {index}-E — grandma kept her glasses on a beaded chain.",
        f"Sentence {index}-F — I could smell the rain before it arrived.",
    ]
    return " ".join(sentences)


def _stub_vector(text: str, *, dim: int) -> list[float]:
    buf = bytearray()
    counter = 0
    h = hashlib.sha256(text.encode("utf-8")).digest()
    while len(buf) < dim * 4:
        buf.extend(hashlib.sha256(h + counter.to_bytes(4, "big")).digest())
        counter += 1
    raw = [int.from_bytes(buf[i * 4 : (i + 1) * 4], "big") for i in range(dim)]
    vec = [((v / (2**32 - 1)) * 2) - 1 for v in raw]
    import math as _m
    n = _m.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / n for x in vec]


def _ts() -> str:
    return (
        datetime.now(tz=timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


# Convenience re-export so tests don't need to know the canonical module.
canonicalize = canonical.canonicalize
