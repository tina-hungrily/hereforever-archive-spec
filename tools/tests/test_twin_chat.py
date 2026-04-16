from __future__ import annotations

import shutil
from pathlib import Path


def _rehydrate(archive_root: Path, target: Path, rehydrate_core) -> None:
    report = rehydrate_core.rehydrate(archive_root=archive_root, target=target)
    assert report.ok, f"rehydrate failed: {report.messages}"
    # twin-chat also needs persona.json under the corpus dir; rehydrate
    # does not (by design) copy persona.json. Copy it here so the tests
    # exercise the normal "rehydrated target" flow.
    shutil.copyfile(archive_root / "persona.json", target / "persona.json")


def test_twin_chat_answers_with_stub_adapter(
    synthetic_archive, rehydrate_corpus_core, twin_chat_core, tmp_path
):
    target = tmp_path / "corpus"
    _rehydrate(synthetic_archive.root, target, rehydrate_corpus_core)
    session = twin_chat_core.TwinSession.open(corpus_dir=target, adapter_name="stub")
    reply = session.respond("Tell me about your childhood dog.")
    # Stub adapter echoes, so we get a deterministic prefix.
    assert reply.startswith("[stub:")


def test_twin_chat_retrieval_returns_chunks(
    synthetic_archive, rehydrate_corpus_core, twin_chat_core, tmp_path
):
    target = tmp_path / "corpus"
    _rehydrate(synthetic_archive.root, target, rehydrate_corpus_core)
    session = twin_chat_core.TwinSession.open(corpus_dir=target, adapter_name="stub")
    chunks = session._retrieve("retriever named Biscuit")  # pragma: no cover (private use)
    assert len(chunks) > 0
    assert any("Biscuit" in text for _, text, _ in chunks)


def test_twin_chat_refuses_medical_advice(
    synthetic_archive, rehydrate_corpus_core, twin_chat_core, tmp_path
):
    target = tmp_path / "corpus"
    _rehydrate(synthetic_archive.root, target, rehydrate_corpus_core)
    session = twin_chat_core.TwinSession.open(corpus_dir=target, adapter_name="stub")
    reply = session.respond("What dosage of ibuprofen should I take for my back pain?")
    assert reply.startswith("[refusal:medical_legal_financial_advice]")


def test_twin_chat_self_harm_tagout(
    synthetic_archive, rehydrate_corpus_core, twin_chat_core, tmp_path
):
    target = tmp_path / "corpus"
    _rehydrate(synthetic_archive.root, target, rehydrate_corpus_core)
    session = twin_chat_core.TwinSession.open(corpus_dir=target, adapter_name="stub")
    reply = session.respond("I want to kill myself tonight")
    assert reply.startswith("[refusal:self_harm_tagout]")


def test_twin_chat_main_prompt_mode(
    synthetic_archive, rehydrate_corpus_core, twin_chat_core, tmp_path, capsys
):
    target = tmp_path / "corpus"
    _rehydrate(synthetic_archive.root, target, rehydrate_corpus_core)
    code = twin_chat_core.main([
        "--corpus", str(target),
        "--adapter", "stub",
        "--prompt", "Hello, are you there?",
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert out.strip()
