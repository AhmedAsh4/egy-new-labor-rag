"""Retrieval over the labour laws (14/2025 and 12/2003), optionally one law at a time.

Three backends:

* **hybrid**: BM25 and bge-m3 rankings fused by reciprocal rank fusion
  (src/hybrid.py). Needs the vector index and Cloudflare keys; if a query
  cannot be embedded it falls back to BM25 for that query.
* **semantic**: the query is embedded with bge-m3 on Cloudflare Workers AI and
  matched against the NumPy index (src/vector_index.py). Needs Cloudflare keys.
* **lexical**: BM25 keyword search (src/lexical.py), built in memory from the
  chunks. Needs nothing; the browser runs the same index.

``SEARCH_BACKEND`` picks one: ``auto`` (default: hybrid when index.npz exists
and Cloudflare keys are set, else lexical), ``hybrid``, ``semantic`` or ``lexical``.
Answer generation lives in src/agent/.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from src.corpus import LAW_ID, Article, load_chunks
from src.embeddings import CloudflareEmbedder, Embedder, EmbeddingError
from src.abstain import confidence
from src.hybrid import DEPTH, fuse
from src.lexical import LexicalIndex
from src.vector_index import VectorIndex, corpus_fingerprint

logger = logging.getLogger(__name__)

DATA = Path("data/files")
DEFAULT_CHUNKS = [DATA / "chunks.json", DATA / "chunks_12_2003.json"]
DEFAULT_INDEX = DATA / "index.npz"
TOP_K = 5


class IndexNotReady(RuntimeError):
    """The vector index has not been built yet (see scripts/build_index.py)."""


@dataclass
class Retrieved:
    article: Article
    score: float


@dataclass
class Signals:
    """How well the best hit matches, for the abstention gate (src/abstain.py)."""

    keyword: float  # idf-weighted share of query terms in the top BM25 article
    dense: float | None = None  # top cosine similarity, when dense search ran

    @property
    def abstain(self) -> bool:
        from src.abstain import should_abstain

        return should_abstain(self.keyword, self.dense)


class LaborRAG:
    def __init__(
        self,
        chunks_files: str | Path | list[str | Path] = DEFAULT_CHUNKS,
        index_file: str | Path = DEFAULT_INDEX,
        embedder: Embedder | None = None,
        top_k: int = TOP_K,
        backend: str | None = None,
        rewriter: Callable[[str], str] | None = None,
    ) -> None:
        paths = [chunks_files] if isinstance(chunks_files, (str, Path)) else list(chunks_files)
        loaded = [a for p in paths if Path(p).exists() for a in load_chunks(p)]
        if not loaded:
            raise FileNotFoundError(f"No chunk files found in {paths}")
        self.articles: dict[str, Article] = {a.id: a for a in loaded}
        self.laws = sorted({a.law for a in loaded})
        self.top_k = top_k
        self._embedder = embedder
        # Optional dialect/English -> formal Arabic rewrite for BM25 (src/query_rewrite.py).
        self.rewriter = rewriter
        self.index: VectorIndex | None = None
        self.lexical = LexicalIndex(loaded)
        choice = (backend or os.environ.get("SEARCH_BACKEND") or "auto").lower()
        if choice not in ("auto", "hybrid", "semantic", "lexical"):
            raise ValueError(f"SEARCH_BACKEND must be auto, hybrid, semantic or lexical, got {choice!r}")
        index_file = Path(index_file)
        if choice != "lexical" and index_file.exists():
            self.index = VectorIndex.load(index_file)
            expected = corpus_fingerprint([a.embedding_text for a in loaded])
            if self.index.fingerprint != expected:
                raise ValueError("index.npz was built from different chunks; rebuild it with scripts/build_index.py")
        has_keys = embedder is not None or bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN"))
        if choice in ("semantic", "hybrid"):
            self.backend = choice
            if self.index is None:
                logger.warning("SEARCH_BACKEND=%s but there is no index at %s.", choice, index_file)
        elif choice == "auto" and self.index is not None and has_keys:
            self.backend = "hybrid"
        else:
            self.backend = "lexical"
        logger.info("Search backend: %s, laws %s.", self.backend, self.laws)

    @property
    def ready(self) -> bool:
        return self.backend == "lexical" or self.index is not None

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = CloudflareEmbedder()
        return self._embedder

    def retrieve(self, query: str, k: int | None = None, law: str | None = LAW_ID) -> list[Retrieved]:
        return self.retrieve_with_signals(query, k, law)[0]

    def retrieve_with_signals(self, query: str, k: int | None = None, law: str | None = LAW_ID) -> tuple[list[Retrieved], Signals]:
        k = k or self.top_k
        kw_query = self.keyword_query(query)
        signals = Signals(confidence(self.lexical, kw_query, law=law))
        if self.backend == "lexical":
            return self._lexical(kw_query, k, law), signals
        if self.index is None:
            raise IndexNotReady("The vector index has not been built yet.")
        try:
            vector = self.embedder.embed([query])[0]
        except EmbeddingError as e:
            if self.backend != "hybrid":
                raise
            logger.warning("Query embedding failed, using BM25 only: %s", e)
            return self._lexical(kw_query, k, law), signals
        dense_hits = self.index.search(vector, DEPTH if self.backend == "hybrid" else k, law=law)
        signals.dense = dense_hits[0].score if dense_hits else None
        if self.backend == "hybrid":
            lex = [h.id for h in self.lexical.search(kw_query, DEPTH, law=law)]
            dense = [h.id for h in dense_hits if h.id in self.articles]
            fused = fuse(lex, dense, k, order=self.lexical.position)
            return [Retrieved(self.articles[i], s) for i, s in fused], signals
        return [Retrieved(self.articles[h.id], h.score) for h in dense_hits if h.id in self.articles], signals

    def keyword_query(self, query: str) -> str:
        """The text BM25 searches: the rewrite (if any) followed by the original question."""
        if self.rewriter is None:
            return query
        rewritten = self.rewriter(query)
        return query if rewritten == query else f"{rewritten} {query}"

    def _lexical(self, kw_query: str, k: int, law: str | None) -> list[Retrieved]:
        return [Retrieved(self.articles[h.id], h.score) for h in self.lexical.search(kw_query, k, law=law)]

    def get(self, article_id: str) -> Article | None:
        return self.articles.get(article_id)
