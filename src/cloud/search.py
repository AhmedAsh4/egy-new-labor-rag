"""Hybrid retrieval for the deployed API: bundled BM25 + Cosmos vector search, fused by RRF.

* BM25 runs in the function, over the chunk files packaged with it (about 1 MB). Cosmos
  full-text search can't do this: it supports English, French, German and Spanish, not Arabic.
* Dense search embeds the question with multilingual-e5-small (8-bit ONNX, in the function: free,
  no rate limit) and asks Cosmos for the nearest chunks with ``VectorDistance``.
* :func:`src.hybrid.fuse` combines both rankings, exactly as the browser and the Docker stack do.

It degrades instead of failing: if the model is missing or Cosmos can't be reached, the
question is answered from BM25 alone and the response says ``mode: "bm25"``.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from src.abstain import Signals, confidence
from src.corpus import LAW_ID, Article, load_chunks
from src.hybrid import DEPTH, fuse
from src.lexical import LexicalIndex, document_text
from src.vector_index import corpus_fingerprint

logger = logging.getLogger(__name__)

# Long articles are split into several rows (src/chunking.py), so fetch more rows than DEPTH articles.
VECTOR_ROWS = 2 * DEPTH
QUERY_PREFIX = "query: "


def default_chunk_files(base: Path) -> list[Path]:
    return [p for p in (base / "chunks.json", base / "chunks_12_2003.json") if p.exists()]


class CloudRetriever:
    def __init__(self, articles: list[Article], store, model_dir: Path | None, embedder=None) -> None:
        self.articles = {a.id: a for a in articles}
        self.lexical = LexicalIndex(articles)
        self.fingerprint = corpus_fingerprint([document_text(a) for a in articles])
        self.store = store
        self.model_dir = model_dir
        self._embedder = embedder
        self._lock = threading.Lock()
        self.why_not_hybrid = ""

    @classmethod
    def from_env(cls, store, data_dir: Path, model_dir: Path) -> "CloudRetriever":
        """CHUNKS_DIR and E5_MODEL_DIR override the packaged locations."""
        data = Path(os.environ.get("CHUNKS_DIR") or data_dir)
        files = default_chunk_files(data)
        if not files:
            raise FileNotFoundError(f"No chunk files in {data}")
        articles = [a for p in files for a in load_chunks(p)]
        return cls(articles, store, Path(os.environ.get("E5_MODEL_DIR") or model_dir))

    def embedder(self):
        """Loaded on the first question, not at cold start, so /health and /stats stay fast."""
        if self._embedder is None and not self.why_not_hybrid:
            with self._lock:
                if self._embedder is None and not self.why_not_hybrid:
                    try:
                        from src.onnx_embedder import OnnxE5Embedder

                        self._embedder = OnnxE5Embedder(self.model_dir, prefix=QUERY_PREFIX)
                    except (ImportError, FileNotFoundError, OSError) as e:
                        self.why_not_hybrid = f"no query model: {e}"
                        logger.warning("Dense search off: %s", self.why_not_hybrid)
        return self._embedder

    def search(self, query: str, k: int = 5, law: str | None = LAW_ID, keyword_query: str | None = None) -> tuple[list[tuple[str, float]], Signals, str]:
        kw = keyword_query or query
        signals = Signals(confidence(self.lexical, kw, law=law))
        lex_hits = self.lexical.search(kw, DEPTH, law=law)
        emb = self.embedder() if self.store is not None else None
        if emb is not None:
            try:
                vector = [float(x) for x in emb.embed([query])[0]]
                rows = self.store.vector_search(vector, VECTOR_ROWS, law)
            except Exception as e:  # noqa: BLE001 - any failure here falls back to BM25 for this question
                logger.warning("Dense search failed, BM25 only: %s", e)
            else:
                dense_ids: list[str] = []
                for r in rows:  # rows come best first; an article counts once, at its best row
                    if r.article_id in self.articles and r.article_id not in dense_ids:
                        dense_ids.append(r.article_id)
                if rows:
                    signals.dense = max(r.score for r in rows)
                fused = fuse([h.id for h in lex_hits], dense_ids[:DEPTH], k, order=self.lexical.position)
                return fused, signals, "hybrid"
        return [(h.id, h.score) for h in lex_hits[:k]], signals, "bm25"
