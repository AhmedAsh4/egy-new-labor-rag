"""The retrieval service: BM25 + multilingual-e5-small + RRF behind one HTTP endpoint.

    uvicorn src.retrieval_service:app --port 8001

``POST /search`` takes a question and returns ranked article ids with the
signals the abstention gate needs. The agent calls it over the internal Docker
network, and the browser may call it instead of downloading the 118 MB model.

It degrades instead of failing:

* hybrid (BM25 + e5, fused by RRF) when the article vectors
  (``DENSE_FILE``, default frontend/public/search-dense.json) and the ONNX
  model (``E5_MODEL_DIR``, filled by the model-fetch job) are both present;
* BM25 only otherwise, or for any query whose embedding fails.

``GET /health`` says which mode is running and why.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src.abstain import Signals, confidence
from src.corpus import LAW_ID, Article, load_chunks
from src.hybrid import DEPTH, DenseIndex, fuse
from src.lexical import LexicalIndex, document_text
from src.vector_index import corpus_fingerprint

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
CHUNKS = [ROOT / "data/files/chunks.json", ROOT / "data/files/chunks_12_2003.json"]
DENSE_FILE = ROOT / "frontend/public/search-dense.json"
MODEL_DIR = Path("/models/multilingual-e5-small")
MAX_QUERY = 500
MAX_CONCURRENT = 4
DEFAULT_ORIGINS = "https://rag.ahmedashraaff.dev,http://localhost:5173,http://localhost:4173,http://localhost"


class Retriever:
    def __init__(self, articles: list[Article], dense: DenseIndex | None = None, embedder=None, why: str = "") -> None:
        self.articles = {a.id: a for a in articles}
        self.laws = sorted({a.law for a in articles})
        self.lexical = LexicalIndex(articles)
        self.dense = dense
        self.embedder = embedder
        self.why = why  # why dense search is off, if it is

    @property
    def mode(self) -> str:
        return "hybrid" if self.dense is not None and self.embedder is not None else "bm25"

    def search(self, query: str, k: int = 5, law: str | None = LAW_ID, keyword_query: str | None = None) -> tuple[list[tuple[str, float]], Signals, str]:
        kw = keyword_query or query
        signals = Signals(confidence(self.lexical, kw, law=law))
        if self.mode == "hybrid":
            try:
                vector = self.embedder.embed([query])[0]
            except Exception as e:  # noqa: BLE001 - fall back to keywords for this query
                logger.warning("Query embedding failed, BM25 only: %s", e)
            else:
                dense_hits = self.dense.search(vector, DEPTH, law=law)
                signals.dense = dense_hits[0].score if dense_hits else None
                lex = [h.id for h in self.lexical.search(kw, DEPTH, law=law)]
                fused = fuse(lex, [h.id for h in dense_hits if h.id in self.articles], k, order=self.lexical.position)
                return fused, signals, "hybrid"
        return [(h.id, h.score) for h in self.lexical.search(kw, k, law=law)], signals, "bm25"


def load_retriever(chunks: list[Path] = CHUNKS, dense_file: Path | None = None, model_dir: Path | None = None) -> Retriever:
    articles = [a for p in chunks if p.exists() for a in load_chunks(p)]
    if not articles:
        raise FileNotFoundError(f"No chunk files in {chunks}")
    dense_file = Path(os.environ.get("DENSE_FILE") or dense_file or DENSE_FILE)
    model_dir = Path(os.environ.get("E5_MODEL_DIR") or model_dir or MODEL_DIR)
    if not dense_file.exists():
        return Retriever(articles, why=f"no article vectors at {dense_file}")
    dense = DenseIndex.load(dense_file)
    fp = corpus_fingerprint([document_text(a) for a in articles])
    if dense.meta.get("fingerprint") and dense.meta["fingerprint"] != fp:
        return Retriever(articles, why="article vectors were built from other chunks; rebuild them")
    try:
        from src.onnx_embedder import OnnxE5Embedder

        embedder = OnnxE5Embedder(model_dir, prefix=dense.meta.get("query_prefix", "query: "))
    except (ImportError, FileNotFoundError) as e:
        return Retriever(articles, dense, why=f"no query model: {e}")
    return Retriever(articles, dense, embedder)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY)
    k: int = Field(5, ge=1, le=20)
    law: Literal["14/2025", "12/2003"] | None = LAW_ID
    # BM25 text when the caller rewrote the question into formal Arabic (dense search keeps `query`)
    keyword_query: str | None = Field(None, max_length=MAX_QUERY * 2)


class Hit(BaseModel):
    id: str
    law: str
    label_ar: str
    label_en: str
    score: float


class SearchResponse(BaseModel):
    mode: str
    results: list[Hit]
    keyword_confidence: float
    dense_top: float | None
    abstain: bool


def create_app(retriever: Retriever | None = None) -> FastAPI:
    r = retriever or load_retriever()
    logger.info("Retrieval mode: %s %s", r.mode, f"({r.why})" if r.why else "")
    slots = threading.BoundedSemaphore(MAX_CONCURRENT)
    app = FastAPI(title="Labour-law retrieval")
    origins = [o.strip() for o in (os.environ.get("ALLOWED_ORIGINS") or DEFAULT_ORIGINS).split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    @app.post("/search", response_model=SearchResponse)
    def search(req: SearchRequest) -> SearchResponse:
        if not req.query.strip():
            raise HTTPException(status_code=422, detail="query is blank")
        if not slots.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="Busy; try again in a moment.")
        try:
            hits, signals, mode = r.search(req.query.strip(), req.k, req.law, req.keyword_query)
        finally:
            slots.release()
        results = [Hit(id=i, law=r.articles[i].law, label_ar=r.articles[i].label_ar, label_en=r.articles[i].label_en, score=s) for i, s in hits]
        return SearchResponse(mode=mode, results=results, keyword_confidence=signals.keyword, dense_top=signals.dense, abstain=signals.abstain)

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "healthy",
            "mode": r.mode,
            "articles": len(r.articles),
            "laws": r.laws,
            "dense_rows": len(r.dense.ids) if r.dense is not None else 0,
            "why_not_hybrid": r.why or None,
        }

    return app


def __getattr__(name: str):
    # `uvicorn src.retrieval_service:app` builds the app on first access, not at import (keeps tests light).
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
