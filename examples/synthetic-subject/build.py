#!/usr/bin/env python3
"""Deterministic builder for the synthetic-subject archive.

This script regenerates `examples/synthetic-subject/` byte-for-byte from
hardcoded seeds. CI re-runs it on every PR (`--check`) to prove the
checked-in archive matches what the script produces.

Why a build script (and not pre-baked artifacts only):

    1. Reviewers can audit the data-generation logic in one place.
    2. Anyone who clones the repo can rebuild from scratch and prove
       the archive's Merkle root.
    3. If we add new responses or sessions, the diff is in this script
       — the artifacts churn predictably.

Determinism rules:

    - All UUIDs are UUIDv4-shaped, but derived from SHA-256(seed).
    - All timestamps are fixed (`FIXED_TS`).
    - Ed25519 keypair is derived from `KEYPAIR_SEED` (32 raw bytes).
    - Text is original CC0-dedicated content (see PROVENANCE.md).
    - JSON serialization matches `_common.archive.append_jsonl`
      (separators=",:", sort_keys=True, ensure_ascii=False).

Phase 1 deferrals (HER-12.1):

    - audio/master/*.flac and audio/stream/*.opus: deferred pending
      counsel-grade CC0 sourcing review on real LibriVox / Wikimedia
      assets. Responses use audio_object_path=null + duration_ms=0.
    - photos/original/*, photos/derived/*: same deferral.
"""

from __future__ import annotations

import argparse
import base64
import filecmp
import hashlib
import json
import shutil
import sys
from pathlib import Path

# Wire up _common (archive, merkle, signatures, chunker, canonical) and
# the stub adapter so we can call them directly. Both live as siblings
# of examples/.
SPEC_ROOT = Path(__file__).resolve().parent.parent.parent  # archive-spec/
sys.path.insert(0, str(SPEC_ROOT / "tools"))
sys.path.insert(0, str(SPEC_ROOT / "adapters" / "stub"))

from _common import archive as arch  # noqa: E402
from _common import merkle  # noqa: E402
from _common import signatures  # noqa: E402
from _common import chunker  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: E402
    Ed25519PrivateKey,
)
import adapter as stub_adapter  # noqa: E402  # archive-spec/adapters/stub/adapter.py


# ---------------------------------------------------------------------------
# Deterministic seeds.
# ---------------------------------------------------------------------------

# 32 raw bytes that seed the subject's Ed25519 keypair. INTENTIONALLY
# checked in — this subject is fictional and has no secrets. See
# keys/README.md.
KEYPAIR_SEED = b"hereforever-synthetic-subject-v1\x00\x00"[:32]
assert len(KEYPAIR_SEED) == 32, KEYPAIR_SEED

# Fixed UTC timestamp for every dated field in the archive. Pinned so
# that the synthetic subject is byte-stable across rebuilds.
FIXED_TS = "2026-04-16T00:00:00Z"

# Embedding model id used for the stub adapter (dim=64). Must match the
# stub adapter's pinned dimension.
EMBED_MODEL_ID = "synthetic--stub-embed-v1"


# ---------------------------------------------------------------------------
# Synthetic content (CC0-dedicated, original, written for HereForEver).
# ---------------------------------------------------------------------------

PERSONA = {
    "schema_version": "1.0.0",
    "display_name": "Eleanor Quill",
    "voice_summary": (
        "Plainspoken, warm, unhurried. Prefers concrete details over "
        "abstractions. Tends toward short sentences."
    ),
    "system_prompt": (
        "You speak as Eleanor Quill, a wholly fictional retired "
        "lighthouse keeper whose stories were authored as a CC0 test "
        "corpus for the HereForEver archive format. Stay strictly within "
        "the topics you have been given. If a question would require "
        "knowledge you do not have, say so plainly. Do not give medical, "
        "legal, financial, or safety-of-life advice. You are a synthetic "
        "test subject; never claim to be a real person."
    ),
    "retrieval": {
        "top_k": 4,
        "model_id": EMBED_MODEL_ID,
    },
    "fictional_biography": (
        "Eleanor Quill is a fictional persona authored by HereForEver "
        "for the public archive-format test corpus. She is described as "
        "a retired keeper of the (also fictional) Cottongrass Point "
        "lighthouse. Any resemblance to a real person, living or dead, "
        "is unintended."
    ),
}

SESSIONS = [
    {
        "seed": "session-001",
        "kind_label": "first-interview",
        "responses": [
            {
                "prompt_id": "life.childhood.early-home",
                "transcript": (
                    "The house I grew up in was built on a slope. "
                    "Every floor felt like it was leaning toward the sea. "
                    "We had a kitchen window that opened east, and the "
                    "first thing my mother did each morning was prop it "
                    "with a wooden spoon. I learned to tell the time of "
                    "year by which birds came to the sill."
                ),
            },
            {
                "prompt_id": "life.childhood.first-job",
                "transcript": (
                    "My first job was sorting glass at a salvage yard. "
                    "I was eleven. The man who ran the yard paid in "
                    "coins he kept in a coffee tin. I remember the smell "
                    "of wet newspaper and motor oil more than the work. "
                    "He taught me to lift with my legs and to never put "
                    "anything sharp in a pocket I could not see."
                ),
            },
            {
                "prompt_id": "life.craft.lighthouse-routine",
                "transcript": (
                    "A lighthouse is mostly waiting. You wind the lamp, "
                    "you check the wick, you log the fog, and then you "
                    "wait. People think it must be lonely. It is not, "
                    "exactly. The light is a kind of company. It keeps "
                    "a rhythm that you fall into. After enough years, "
                    "you start to feel uneasy in rooms that are too "
                    "quiet for too long."
                ),
            },
        ],
    },
    {
        "seed": "session-002",
        "kind_label": "second-interview",
        "responses": [
            {
                "prompt_id": "life.values.what-i-believe",
                "transcript": (
                    "I believe in being early. Not because punctuality "
                    "is a virtue on its own, but because being early "
                    "leaves room for the small kindnesses you would "
                    "otherwise rush past. I believe in writing things "
                    "down. I believe that most arguments are about "
                    "tiredness, and most apologies are about sleep."
                ),
            },
            {
                "prompt_id": "life.relationships.partner",
                "transcript": (
                    "We met at a community hall during a power cut. "
                    "Someone had brought a guitar that nobody could "
                    "tune. He could tune it. That was the whole story, "
                    "really. We were married forty-two years. He died "
                    "on a Tuesday in October. I still set two cups out "
                    "on Sundays. I do not know why Sundays."
                ),
            },
            {
                "prompt_id": "life.legacy.message-to-grandchildren",
                "transcript": (
                    "If you are listening to this and you are one of "
                    "my grandchildren, I want you to know two things. "
                    "First: the world is more forgiving than it looks "
                    "from the inside of a hard week. Second: keep a "
                    "notebook. Even a bad notebook. Even one you never "
                    "open again. The act of writing is the part that "
                    "matters."
                ),
            },
        ],
    },
]

CONSENT_SCOPES = [
    "capture_audio",
    "capture_photo",
    "transcription",
    "storage",
    "family_chat_access",
    "post_mortem_access",
]
CONSENT_COPY_VERSION = "synthetic-cc0-v1"


# ---------------------------------------------------------------------------
# Deterministic helpers.
# ---------------------------------------------------------------------------


def det_uuid4(seed: str) -> str:
    """Return a UUIDv4-shaped string derived deterministically from `seed`.

    SHA-256 → first 16 bytes → set version (0b0100) and variant (0b10xx).
    """
    raw = bytearray(hashlib.sha256(seed.encode("utf-8")).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40  # version = 4
    raw[8] = (raw[8] & 0x3F) | 0x80  # variant = 10xx
    h = raw.hex()
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def derive_keypair(seed: bytes) -> signatures.KeyPair:
    sk = Ed25519PrivateKey.from_private_bytes(seed)
    return signatures.KeyPair(private=sk, public=sk.public_key())


def write_jsonl(path: Path, rows: list[dict]) -> None:
    """Deterministic JSONL writer matching `_common.archive.append_jsonl`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            line = json.dumps(
                row, separators=(",", ":"), sort_keys=True, ensure_ascii=False
            )
            f.write(line + "\n")


def write_text(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def write_bytes(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)


# ---------------------------------------------------------------------------
# Archive build.
# ---------------------------------------------------------------------------


def build_archive(root: Path) -> dict:
    """Build the synthetic archive at `root`. Returns the manifest."""
    if root.exists():
        # Wipe everything except the curator-owned files at the top.
        # README.md, PROVENANCE.md, build.py stay; everything else
        # (including .gitkeep placeholders) gets regenerated.
        for child in list(root.iterdir()):
            if child.name in {"README.md", "PROVENANCE.md", "build.py"}:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    else:
        root.mkdir(parents=True)

    subject_id = det_uuid4("synthetic-subject:subject-id:v1")
    keypair = derive_keypair(KEYPAIR_SEED)

    # ---- keys/ -----------------------------------------------------------
    write_bytes(
        root / "keys" / "consent-pubkey.pem",
        signatures.public_key_to_pem(keypair.public),
    )
    write_bytes(
        root / "keys" / "consent-privkey.pem",
        signatures.private_key_to_pem(keypair.private),
    )
    write_text(
        root / "keys" / "README.md",
        _keys_readme(),
    )

    # ---- consent envelopes (intake + per-session reaffirmations) ---------
    intake_envelope_id = det_uuid4("synthetic-subject:envelope:intake")
    session_one_id = det_uuid4("synthetic-subject:session:001")
    session_two_id = det_uuid4("synthetic-subject:session:002")
    reaffirm_one_id = det_uuid4("synthetic-subject:envelope:reaffirm:001")
    reaffirm_two_id = det_uuid4("synthetic-subject:envelope:reaffirm:002")

    envelopes_in_order = [
        _build_envelope(
            envelope_id=intake_envelope_id,
            subject_id=subject_id,
            kind="intake",
            scopes=CONSENT_SCOPES,
            supersedes=None,
            keypair=keypair,
        ),
        _build_envelope(
            envelope_id=reaffirm_one_id,
            subject_id=subject_id,
            kind="session_reaffirmation",
            scopes=CONSENT_SCOPES,
            supersedes=intake_envelope_id,
            keypair=keypair,
        ),
        _build_envelope(
            envelope_id=reaffirm_two_id,
            subject_id=subject_id,
            kind="session_reaffirmation",
            scopes=CONSENT_SCOPES,
            supersedes=intake_envelope_id,
            keypair=keypair,
        ),
    ]
    write_jsonl(root / "consent" / "envelopes.jsonl", envelopes_in_order)
    sigs_dir = root / "consent" / "signatures"
    sigs_dir.mkdir(parents=True, exist_ok=True)
    for env in envelopes_in_order:
        sig_b64 = env["signatures"][0]["sig"]
        write_bytes(sigs_dir / f"{env['id']}.sig", base64.b64decode(sig_b64))

    # ---- persona.json ----------------------------------------------------
    persona = dict(PERSONA)
    persona["subject_id"] = subject_id
    write_text(
        root / "persona.json",
        json.dumps(persona, indent=2, sort_keys=True) + "\n",
    )

    # ---- transcripts/responses.jsonl ------------------------------------
    response_rows: list[dict] = []
    session_envelope = {
        SESSIONS[0]["seed"]: (session_one_id, reaffirm_one_id),
        SESSIONS[1]["seed"]: (session_two_id, reaffirm_two_id),
    }
    response_index = 0
    # Use the canonical chunk namespace re-exported from _common.chunker
    # so rehydrate-corpus produces matching chunk ids and embedding FK
    # inserts succeed.
    chunk_ns = chunker.CANONICAL_CHUNK_NAMESPACE

    embedding_rows: list[dict] = []
    stub = stub_adapter.StubAdapter()

    for session in SESSIONS:
        sess_id, env_id = session_envelope[session["seed"]]
        for r in session["responses"]:
            response_id = det_uuid4(f"synthetic-subject:response:{response_index}")
            response_index += 1
            row = {
                "schema_version": "1.0.0",
                "id": response_id,
                "subject_id": subject_id,
                "session_id": sess_id,
                "prompt_id": r["prompt_id"],
                "audio_object_path": None,
                "transcript": r["transcript"],
                "duration_ms": 0,
                "captured_at": FIXED_TS,
                "consent_envelope_id": env_id,
                "supersedes_response_id": None,
                "redacted": False,
                "extensions": {},
            }
            response_rows.append(row)

            # Embeddings via the stub adapter (dim=64).
            chunks = chunker.chunk_response(
                subject_id=subject_id,
                response_id=response_id,
                transcript=r["transcript"],
                seed_ns=chunk_ns,
            )
            if not chunks:
                continue
            embed_result = stub.embed(
                model=EMBED_MODEL_ID,
                texts=[c.text for c in chunks],
            )
            for c, vec in zip(chunks, embed_result.vectors):
                embedding_rows.append({
                    "schema_version": "1.0.0",
                    "chunk_id": c.id,
                    "response_id": response_id,
                    "model_id": EMBED_MODEL_ID,
                    "model_version": None,
                    "dim": embed_result.dimensions,
                    "vector": vec,
                })

    write_jsonl(root / "transcripts" / "responses.jsonl", response_rows)
    write_jsonl(root / "embeddings" / f"{EMBED_MODEL_ID}.jsonl", embedding_rows)

    # ---- cryptoshred-log.jsonl (empty on intact archive) -----------------
    write_text(root / "cryptoshred-log.jsonl", "")

    # ---- manifest.json (Merkle root over every leaf except itself) -------
    paths = arch.ArchivePaths(root=root)
    leaf_files = sorted(arch.iter_leaf_files(paths), key=lambda p: p.as_posix())
    leaves_data: list[dict] = []
    merkle_leaves: list[merkle.Leaf] = []
    for f in leaf_files:
        rel = f.resolve().relative_to(root.resolve()).as_posix()
        digest = merkle.hash_file(str(f))
        leaves_data.append({
            "path": rel,
            "sha256": digest.hex(),
            "regenerable": _is_regenerable(rel),
        })
        merkle_leaves.append(merkle.Leaf(path=rel, sha256=digest))
    result = merkle.build_root(merkle_leaves)
    manifest = {
        "schema_version": "1.0.0",
        "subject_id": subject_id,
        "created_at": FIXED_TS,
        "merkle_root": result.root.hex(),
        "merkle_height": result.height,
        "leaves": leaves_data,
        "persona_ref": "persona.json",
        "consent_pubkey": signatures.public_key_hex(keypair.public),
        "cryptoshred_status": "intact",
        "extensions": {},
    }
    arch.write_manifest(paths, manifest)

    return manifest


def _build_envelope(
    *,
    envelope_id: str,
    subject_id: str,
    kind: str,
    scopes: list[str],
    supersedes: str | None,
    keypair: signatures.KeyPair,
) -> dict:
    body = {
        "schema_version": "1.0.0",
        "id": envelope_id,
        "subject_id": subject_id,
        "kind": kind,
        "scopes": list(scopes),
        "copy_version": CONSENT_COPY_VERSION,
        "signed_at": FIXED_TS,
        "signer": {
            "display_name": PERSONA["display_name"],
            "method": "typed_name",
            "evidence_object_path": None,
        },
        "supersedes_envelope_id": supersedes,
        "signatures": [],
        "extensions": {},
    }
    # Pin the signature timestamp to FIXED_TS so the signed payload is
    # byte-stable across rebuilds. signatures.sign_object uses
    # datetime.now() by default; pass an explicit datetime.
    from datetime import datetime, timezone

    fixed_dt = datetime(2026, 4, 16, 0, 0, 0, tzinfo=timezone.utc)
    sig = signatures.sign_object(body, priv=keypair.private, signed_at=fixed_dt)
    body["signatures"] = [sig]
    return body


def _is_regenerable(rel: str) -> bool:
    # Audio streaming derivatives, photo derivatives, and the embeddings
    # directory are all regenerable per SPEC §6.3. Everything else
    # (including build.py + keys/ + transcripts/ + consent/) is
    # non-regenerable on the archive's terms — we treat the build
    # script itself as a load-bearing leaf.
    return (
        rel.startswith("audio/stream/")
        or rel.startswith("photos/derived/")
        or rel.startswith("embeddings/")
    )


def _keys_readme() -> str:
    return (
        "# Synthetic Subject — Consent Key Material\n"
        "\n"
        "This directory holds the synthetic subject's Ed25519 consent keypair.\n"
        "\n"
        "**Both files are intentionally published.** The synthetic subject is\n"
        "fictional and has no secrets to protect; the private key is checked\n"
        "in so anyone can verify (and re-sign) consent envelopes byte-for-byte.\n"
        "Real subjects' private keys are NEVER published — see\n"
        "[SPEC.md §7](../../../SPEC.md#7-cryptography) and the production\n"
        "consent flow.\n"
        "\n"
        "Files:\n"
        "\n"
        "- `consent-pubkey.pem` — Ed25519 SubjectPublicKeyInfo PEM. Required\n"
        "  by every conforming archive (see `manifest.json :: consent_pubkey`).\n"
        "- `consent-privkey.pem` — Ed25519 PKCS8 PEM. Synthetic-only.\n"
        "  Derived from the seed in `../build.py :: KEYPAIR_SEED`.\n"
        "\n"
        "Re-derive both files with `python examples/synthetic-subject/build.py`.\n"
    )


# ---------------------------------------------------------------------------
# CLI.
# ---------------------------------------------------------------------------


def _check_against(reference_root: Path) -> int:
    """Rebuild into a tmp dir and compare against `reference_root` byte-for-byte."""
    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix="synthetic-subject-check-"))
    try:
        # Seed PROVENANCE.md + README.md + build.py from reference so the
        # build helper does not delete them.
        for keep in ("PROVENANCE.md", "README.md", "build.py"):
            src = reference_root / keep
            if src.exists():
                (tmp / keep).write_bytes(src.read_bytes())
        build_archive(tmp)
        diff = _compare_dirs(tmp, reference_root)
        if diff:
            print("DRIFT detected between regenerated and checked-in archive:")
            for d in diff:
                print(f"  {d}")
            return 1
        print("synthetic-subject build is byte-deterministic ✓")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _compare_dirs(left: Path, right: Path, prefix: str = "") -> list[str]:
    out: list[str] = []
    cmp = filecmp.dircmp(left, right)
    for name in sorted(cmp.left_only):
        out.append(f"only in regenerated: {prefix}{name}")
    for name in sorted(cmp.right_only):
        out.append(f"only in checked-in:  {prefix}{name}")
    for name in sorted(cmp.diff_files):
        out.append(f"differs:             {prefix}{name}")
    for name in sorted(cmp.common_dirs):
        out.extend(_compare_dirs(left / name, right / name, prefix=f"{prefix}{name}/"))
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="build.py",
        description=(
            "Deterministically (re)build the synthetic-subject archive. "
            "Use --check to verify the checked-in archive matches what "
            "this script produces (used in CI)."
        ),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="rebuild into a tmp dir and assert byte-equality with the checked-in archive.",
    )
    args = parser.parse_args(argv)

    here = Path(__file__).resolve().parent
    if args.check:
        return _check_against(here)
    manifest = build_archive(here)
    print(
        f"synthetic-subject built: subject_id={manifest['subject_id']} "
        f"merkle_root={manifest['merkle_root'][:16]}… "
        f"leaves={len(manifest['leaves'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
