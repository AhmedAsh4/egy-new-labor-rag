import json

import numpy as np
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from src.corpus import load_chunks  # noqa: E402
from src.hybrid import DENSE_FORMAT, DenseIndex, quantize  # noqa: E402
from src.lexical import document_text  # noqa: E402
from src.retrieval_service import Retriever, create_app, load_retriever  # noqa: E402
from src.vector_index import corpus_fingerprint  # noqa: E402
from tests.conftest import CHUNKS  # noqa: E402
from tests.fakes import FakeEmbedder  # noqa: E402

ARTICLES = load_chunks(CHUNKS)


def dense_index(articles=ARTICLES, fingerprint=None):
    vectors = quantize(FakeEmbedder().embed([document_text(a) for a in articles]))
    meta = {"model": "fake", "query_prefix": "query: ", "fingerprint": fingerprint or corpus_fingerprint([document_text(a) for a in articles])}
    return DenseIndex([a.id for a in articles], [a.law for a in articles], vectors, meta)


class Broken:
    def embed(self, texts):
        raise RuntimeError("model crashed")


def test_bm25_mode_without_vectors():
    r = Retriever(ARTICLES, why="no vectors")
    hits, signals, mode = r.search("الإجازة السنوية", 5)
    assert mode == "bm25" and r.mode == "bm25"
    assert len(hits) == 5 and signals.dense is None


def test_hybrid_mode_fuses_and_reports_dense_signal():
    r = Retriever(ARTICLES, dense_index(), FakeEmbedder())
    query = ARTICLES[50].content
    hits, signals, mode = r.search(query, 5)
    assert mode == "hybrid"
    assert hits[0][0] == ARTICLES[50].id  # first in both rankings
    assert signals.dense is not None and signals.dense > 0.9


def test_embedding_failure_falls_back_to_bm25():
    r = Retriever(ARTICLES, dense_index(), Broken())
    hits, signals, mode = r.search("الإجازة السنوية", 3)
    assert mode == "bm25" and len(hits) == 3


def test_keyword_query_drives_bm25_and_confidence():
    r = Retriever(ARTICLES)
    _, off, _ = r.search("how many leave days")
    _, on, _ = r.search("how many leave days", keyword_query="الإجازة السنوية للعامل")
    assert on.keyword > off.keyword


def test_search_endpoint_contract():
    c = TestClient(create_app(Retriever(ARTICLES)))
    r = c.post("/search", json={"query": "الإجازة السنوية", "k": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "bm25"
    assert len(body["results"]) == 3
    assert set(body["results"][0]) == {"id", "law", "label_ar", "label_en", "score"}
    assert body["results"][0]["law"] == "14/2025"
    assert isinstance(body["abstain"], bool) and body["dense_top"] is None


def test_search_validates_input():
    c = TestClient(create_app(Retriever(ARTICLES)))
    assert c.post("/search", json={"query": ""}).status_code == 422
    assert c.post("/search", json={"query": "   "}).status_code == 422
    assert c.post("/search", json={"query": "x" * 501}).status_code == 422
    assert c.post("/search", json={"query": "x", "k": 21}).status_code == 422
    assert c.post("/search", json={"query": "x", "law": "99/1999"}).status_code == 422


def test_busy_service_answers_429(monkeypatch):
    import src.retrieval_service as svc

    monkeypatch.setattr(svc, "MAX_CONCURRENT", 0 + 1)
    r = Retriever(ARTICLES)
    app = create_app(r)
    # Hold the only slot by searching from inside a search.
    inner = {}

    def nested(*a, **k):
        inner["status"] = TestClient(app).post("/search", json={"query": "عمل"}).status_code
        return [], svc.Signals(1.0), "bm25"

    r.search = nested
    assert TestClient(app).post("/search", json={"query": "عمل"}).status_code == 200
    assert inner["status"] == 429


def test_health_says_why_not_hybrid():
    body = TestClient(create_app(Retriever(ARTICLES, why="no article vectors"))).get("/health").json()
    assert body["status"] == "healthy" and body["mode"] == "bm25"
    assert body["why_not_hybrid"] == "no article vectors"
    assert body["articles"] == len(ARTICLES)


def test_load_retriever_without_files_is_bm25(tmp_path, monkeypatch):
    monkeypatch.delenv("DENSE_FILE", raising=False)
    monkeypatch.delenv("E5_MODEL_DIR", raising=False)
    r = load_retriever([CHUNKS], tmp_path / "missing.json", tmp_path / "model")
    assert r.mode == "bm25" and "no article vectors" in r.why


def test_load_retriever_rejects_stale_vectors(tmp_path, monkeypatch):
    monkeypatch.delenv("DENSE_FILE", raising=False)
    path = tmp_path / "dense.json"
    path.write_text(json.dumps(dense_index(fingerprint="stale").to_dict()))
    r = load_retriever([CHUNKS], path, tmp_path / "model")
    assert r.mode == "bm25" and "rebuild" in r.why


def test_load_retriever_without_model_keeps_bm25(tmp_path, monkeypatch):
    monkeypatch.delenv("DENSE_FILE", raising=False)
    monkeypatch.delenv("E5_MODEL_DIR", raising=False)
    path = tmp_path / "dense.json"
    path.write_text(json.dumps(dense_index().to_dict()))
    r = load_retriever([CHUNKS], path, tmp_path / "model")
    assert r.mode == "bm25" and "no query model" in r.why
    assert r.dense is not None and DENSE_FORMAT == 1
