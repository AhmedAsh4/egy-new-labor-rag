from pathlib import Path

import pytest

from scripts.build_index import build
from src.corpus import parse_old_law, save_chunks
from src.rag import IndexNotReady, LaborRAG
from tests.fakes import FakeEmbedder
from tests.old_law_sample import OLD_SNIPPET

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


def test_old_law_chunks_join_the_index_and_searches_filter_by_law(tmp_path):
    old = parse_old_law(OLD_SNIPPET)
    old_path = tmp_path / "old.json"
    save_chunks(old, old_path)
    path = tmp_path / "both.npz"
    index = build([CHUNKS, old_path], path, FakeEmbedder())
    assert len(index) == 311 + len(old)
    rag = LaborRAG([CHUNKS, old_path], path, embedder=FakeEmbedder())
    assert rag.laws == ["12/2003", "14/2025"]
    query = old[1].content
    old_hits = rag.retrieve(query, k=2, law="12/2003")
    assert old_hits[0].article.id == "12/2003:2"
    assert all(h.article.law == "12/2003" for h in old_hits)
    assert all(h.article.law == "14/2025" for h in rag.retrieve(query, k=3))
    assert {h.article.law for h in rag.retrieve(query, k=400, law=None)} == {"12/2003", "14/2025"}


def test_missing_old_law_file_is_skipped(built, tmp_path):
    path, _ = built
    rag = LaborRAG([CHUNKS, tmp_path / "absent.json"], path, embedder=FakeEmbedder())
    assert rag.laws == ["14/2025"]


def test_missing_index_is_reported_not_fatal(tmp_path):
    rag = LaborRAG(CHUNKS, tmp_path / "missing.npz", embedder=FakeEmbedder(), backend="semantic")
    assert not rag.ready
    with pytest.raises(IndexNotReady):
        rag.retrieve("x")
    # with the default backend choice, keyword search takes over
    assert LaborRAG(CHUNKS, tmp_path / "missing.npz", embedder=FakeEmbedder()).ready


def test_index_from_other_chunks_is_rejected(tmp_path, built):
    _, index = built
    index.fingerprint = "stale"
    path = tmp_path / "stale.npz"
    index.save(path)
    with pytest.raises(ValueError, match="rebuild"):
        LaborRAG(CHUNKS, path, embedder=FakeEmbedder())


def test_auto_picks_hybrid_and_fuses_both_rankings(built):
    path, _ = built
    rag = LaborRAG(CHUNKS, path, embedder=FakeEmbedder())
    assert rag.backend == "hybrid"
    query = rag.articles["124"].content
    hits = rag.retrieve(query, k=5)
    assert hits[0].article.id == "124"
    # RRF scores: at most 2 / 61 (first in both rankings), strictly descending or tied
    assert hits[0].score == pytest.approx(2 / 61)
    assert all(a.score >= b.score for a, b in zip(hits, hits[1:]))


def test_hybrid_falls_back_to_bm25_when_embedding_fails(built):
    from src.embeddings import EmbeddingError

    class Broken(FakeEmbedder):
        def embed(self, texts):
            raise EmbeddingError("offline")

    path, _ = built
    rag = LaborRAG(CHUNKS, path, embedder=Broken(), backend="hybrid")
    lexical = LaborRAG(CHUNKS, path, backend="lexical")
    q = "مهلة الإخطار"
    assert [h.article.id for h in rag.retrieve(q)] == [h.article.id for h in lexical.retrieve(q)]
