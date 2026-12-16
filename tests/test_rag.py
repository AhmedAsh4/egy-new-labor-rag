from pathlib import Path

import pytest

from scripts.build_index import build
from src.rag import IndexNotReady, LaborRAG
from tests.fakes import FakeEmbedder

CHUNKS = Path(__file__).resolve().parent.parent / "data/files/chunks.json"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    path = tmp_path_factory.mktemp("idx") / "index.npz"
    embedder = FakeEmbedder()
    index = build(CHUNKS, path, embedder)
    return path, index


def test_build_embeds_every_chunk_once(built):
    _, index = built
    assert len(index) == 311
    assert index.model == "fake-bge-m3"
    assert {"issuance-1", "1", "298"} <= set(index.ids)


def test_retrieve_finds_the_article_with_the_same_words(built):
    path, _ = built
    rag = LaborRAG(CHUNKS, path, embedder=FakeEmbedder())
    query = rag.articles["124"].content
    hits = rag.retrieve(query, k=3)
    assert hits[0].article.id == "124"
    assert all(h.article.law == "14/2025" for h in hits)


def test_prompt_includes_definitions_and_citations(built):
    path, _ = built
    rag = LaborRAG(CHUNKS, path, embedder=FakeEmbedder())
    prompt = rag.build_prompt("سؤال", rag.retrieve(rag.articles["156"].content, k=2))
    assert "[Article 1]" in prompt and "[Article 2]" in prompt and "[Article 156]" in prompt


def test_missing_index_is_reported_not_fatal(tmp_path):
    rag = LaborRAG(CHUNKS, tmp_path / "missing.npz", embedder=FakeEmbedder())
    assert not rag.ready
    with pytest.raises(IndexNotReady):
        rag.retrieve("x")


def test_index_from_other_chunks_is_rejected(tmp_path, built):
    _, index = built
    index.fingerprint = "stale"
    path = tmp_path / "stale.npz"
    index.save(path)
    with pytest.raises(ValueError, match="rebuild"):
        LaborRAG(CHUNKS, path, embedder=FakeEmbedder())
