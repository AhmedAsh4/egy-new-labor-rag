import io
import json
import urllib.error

import pytest

import src.remote_rag as remote
from src.remote_rag import RemoteRAG, RetrievalUnavailable
from tests.conftest import CHUNKS


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_for(reply, seen):
    def opener(req, timeout):
        seen.append(json.loads(req.data))
        r = reply(len(seen))
        if isinstance(r, Exception):
            raise r
        return Response(json.dumps(r).encode())

    return opener


OK = {"mode": "hybrid", "results": [{"id": "124", "law": "14/2025", "label_ar": "", "label_en": "", "score": 0.03}, {"id": "nope", "law": "14/2025", "label_ar": "", "label_en": "", "score": 0.02}], "keyword_confidence": 0.9, "dense_top": 0.91, "abstain": False}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(remote, "BACKOFF_S", 0)


def test_hits_resolve_to_local_articles_and_signals_come_back():
    seen = []
    rag = RemoteRAG("http://retrieval:8001/", CHUNKS, opener=opener_for(lambda n: OK, seen))
    hits, signals = rag.retrieve_with_signals("الإجازة", k=3, law="14/2025")
    assert [h.article.id for h in hits] == ["124"]  # unknown ids dropped
    assert signals.keyword == 0.9 and signals.dense == 0.91 and not signals.abstain
    assert seen == [{"query": "الإجازة", "k": 3, "law": "14/2025"}]
    assert rag.mode == "hybrid" and rag.backend == "remote" and rag.ready
    assert rag.get("124").law == "14/2025" and "14/2025" in rag.laws


def test_rewrite_is_sent_as_keyword_query():
    seen = []
    rag = RemoteRAG("http://r", CHUNKS, rewriter=lambda q: "الإجازة السنوية", opener=opener_for(lambda n: OK, seen))
    rag.retrieve("how many leave days")
    assert seen[0]["query"] == "how many leave days"
    assert seen[0]["keyword_query"] == "الإجازة السنوية how many leave days"


def test_busy_service_is_retried():
    seen = []
    busy = urllib.error.HTTPError("http://r/search", 429, "busy", {}, None)
    rag = RemoteRAG("http://r", CHUNKS, opener=opener_for(lambda n: busy if n == 1 else OK, seen))
    assert len(rag.retrieve("x")) == 1 and len(seen) == 2


@pytest.mark.parametrize("err", [urllib.error.URLError("refused"), urllib.error.HTTPError("u", 500, "x", {}, None), TimeoutError()])
def test_failures_become_retrieval_unavailable(err):
    rag = RemoteRAG("http://r", CHUNKS, opener=opener_for(lambda n: err, []))
    with pytest.raises(RetrievalUnavailable):
        rag.retrieve("x")


def test_against_the_real_service():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from src.corpus import load_chunks
    from src.retrieval_service import Retriever, create_app

    client = TestClient(create_app(Retriever(load_chunks(CHUNKS))))

    def opener(req, timeout):
        r = client.post(req.full_url.removeprefix("http://retrieval"), content=req.data, headers=dict(req.headers))
        return Response(r.content)

    hits, signals = RemoteRAG("http://retrieval", CHUNKS, opener=opener).retrieve_with_signals("الإجازة السنوية", k=4)
    assert len(hits) == 4 and signals.dense is None and signals.keyword > 0.5


def test_agent_api_uses_remote_rag_when_retrieval_url_is_set(monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("langgraph")
    monkeypatch.setenv("RETRIEVAL_URL", "http://retrieval:8001")
    from src.api import create_app

    app = create_app(mapping=None)
    from fastapi.testclient import TestClient

    assert TestClient(app).get("/health").json()["search"] == "remote"
