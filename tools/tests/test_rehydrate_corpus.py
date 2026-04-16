from __future__ import annotations

import sqlite3
from pathlib import Path


def test_sqlite_default_load(synthetic_archive, rehydrate_corpus_core, tmp_path):
    target = tmp_path / "corpus"
    report = rehydrate_corpus_core.rehydrate(
        archive_root=synthetic_archive.root,
        target=target,
    )
    assert report.ok is True
    assert report.exit_code == 0
    assert report.responses == 3  # fixture default n_responses
    assert report.chunks > 0
    assert report.embeddings == report.chunks  # 1:1 in the fixture

    db_path = target / "corpus.db"
    assert db_path.exists()
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM responses").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == report.chunks
        assert conn.execute("SELECT COUNT(*) FROM embeddings").fetchone()[0] == report.embeddings


def test_mixed_embeddings_refused_without_flag(
    synthetic_archive_mixed, rehydrate_corpus_core, tmp_path
):
    target = tmp_path / "corpus-mixed"
    report = rehydrate_corpus_core.rehydrate(
        archive_root=synthetic_archive_mixed.root,
        target=target,
    )
    assert report.ok is False
    assert report.exit_code == rehydrate_corpus_core.EXIT_MIXED_EMBEDDINGS


def test_mixed_embeddings_allowed_with_flag(
    synthetic_archive_mixed, rehydrate_corpus_core, tmp_path
):
    target = tmp_path / "corpus-mixed-ok"
    report = rehydrate_corpus_core.rehydrate(
        archive_root=synthetic_archive_mixed.root,
        target=target,
        allow_mixed_embeddings=True,
    )
    assert report.ok is True


def test_unsupported_object_store_scheme_exits_correctly(
    synthetic_archive, rehydrate_corpus_core, tmp_path
):
    target = tmp_path / "corpus"
    report = rehydrate_corpus_core.rehydrate(
        archive_root=synthetic_archive.root,
        target=target,
        object_store="s3://my-bucket/path",
    )
    assert report.exit_code == rehydrate_corpus_core.EXIT_OBJECT_STORE


def test_local_dir_copies_assets(synthetic_archive, rehydrate_corpus_core, tmp_path):
    # Seed an audio + photo asset into the synthetic archive so there's
    # something to copy. (The base fixture has no audio/photos directories
    # because audio/photo capture is out of scope for the tool tests; we
    # add minimal placeholders here.)
    audio_master = synthetic_archive.root / "audio" / "master"
    audio_master.mkdir(parents=True, exist_ok=True)
    (audio_master / "r1.flac").write_bytes(b"FLAC-stub")
    photos_orig = synthetic_archive.root / "photos" / "original"
    photos_orig.mkdir(parents=True, exist_ok=True)
    (photos_orig / "p1.jpg").write_bytes(b"JPEG-stub")

    # We intentionally do NOT re-rehash the manifest here — rehydrate
    # doesn't check manifest integrity; that's verify-archive's job.
    target = tmp_path / "corpus-local"
    report = rehydrate_corpus_core.rehydrate(
        archive_root=synthetic_archive.root,
        target=target,
        object_store="local-dir://objects",
    )
    assert report.ok is True
    assert (target / "objects" / "audio" / "master" / "r1.flac").exists()
    assert (target / "objects" / "photos" / "original" / "p1.jpg").exists()
    assert report.assets_copied == 2
