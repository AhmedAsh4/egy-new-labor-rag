"""Retrieval over the labour laws (14/2025 and 12/2003), optionally one law at a time.

Two backends:

* **semantic**: the query is embedded with bge-m3 on Cloudflare Workers AI and
  matched against the NumPy index (src/vector_index.py). Needs Cloudflare keys.
* **lexical**: BM25 keyword search (src/lexical.py), built in memory from the
  chunks. Needs nothing; the browser runs the same index.

``SEARCH_BACKEND`` picks one: ``auto`` (default: semantic when index.npz exists
and Cloudflare keys are set, else lexical), ``semantic`` or ``lexical``.
Answer generation lives in src/agent/.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from src.corpus import LAW_ID, Article, load_chunks
from src.embeddings import CloudflareEmbedder, Embedder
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


class LaborRAG:
    def __init__(
        self,
        chunks_files: str | Path | list[str | Path] = DEFAULT_CHUNKS,
        index_file: str | Path = DEFAULT_INDEX,
        embedder: Embedder | None = None,
        top_k: int = TOP_K,
        backend: str | None = None,
    ) -> None:
        paths = [chunks_files] if isinstance(chunks_files, (str, Path)) else list(chunks_files)
        loaded = [a for p in paths if Path(p).exists() for a in load_chunks(p)]
        if not loaded:
            raise FileNotFoundError(f"No chunk files found in {paths}")
        self.articles: dict[str, Article] = {a.id: a for a in loaded}
        self.laws = sorted({a.law for a in loaded})
        self.top_k = top_k
        self._embedder = embedder
        self.index: VectorIndex | None = None
        self.lexical = LexicalIndex(loaded)
        choice = (backend or os.environ.get("SEARCH_BACKEND") or "auto").lower()
        if choice not in ("auto", "semantic", "lexical"):
            raise ValueError(f"SEARCH_BACKEND must be auto, semantic or lexical, got {choice!r}")
        index_file = Path(index_file)
        if choice != "lexical" and index_file.exists():
            self.index = VectorIndex.load(index_file)
            expected = corpus_fingerprint([a.embedding_text for a in loaded])
            if self.index.fingerprint != expected:
                raise ValueError("index.npz was built from different chunks; rebuild it with scripts/build_index.py")
        has_keys = embedder is not None or bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN"))
        if choice == "semantic":
            self.backend = "semantic"
            if self.index is None:
                logger.warning("SEARCH_BACKEND=semantic but there is no index at %s.", index_file)
        elif choice == "auto" and self.index is not None and has_keys:
            self.backend = "semantic"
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
        if self.backend == "lexical":
            hits = self.lexical.search(query, k or self.top_k, law=law)
            return [Retrieved(self.articles[h.id], h.score) for h in hits]
        if self.index is None:
            raise IndexNotReady("The vector index has not been built yet.")
        vector = self.embedder.embed([query])[0]
        hits = self.index.search(vector, k or self.top_k, law=law)
        return [Retrieved(self.articles[h.id], h.score) for h in hits if h.id in self.articles]

    def get(self, article_id: str) -> Article | None:
        return self.articles.get(article_id)
