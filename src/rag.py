"""Retrieval over the labour laws.

The query is embedded with bge-m3 on Cloudflare Workers AI and matched against
a NumPy index of the articles (src/vector_index.py). The index holds Law
14/2025 and, once its text is added, Law 12/2003; each search can be limited to
one law. Answer generation lives in src/agent/.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from src.corpus import LAW_ID, Article, load_chunks
from src.embeddings import CloudflareEmbedder, Embedder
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
        index_file = Path(index_file)
        if index_file.exists():
            self.index = VectorIndex.load(index_file)
            expected = corpus_fingerprint([a.embedding_text for a in loaded])
            if self.index.fingerprint != expected:
                raise ValueError("index.npz was built from different chunks; rebuild it with scripts/build_index.py")
            logger.info("Loaded %d vectors (%s) for laws %s.", len(self.index), self.index.model, self.laws)
        else:
            logger.warning("No vector index at %s; run `python -m scripts.build_index` once Cloudflare keys exist.", index_file)

    @property
    def ready(self) -> bool:
        return self.index is not None

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = CloudflareEmbedder()
        return self._embedder

    def retrieve(self, query: str, k: int | None = None, law: str | None = LAW_ID) -> list[Retrieved]:
        if self.index is None:
            raise IndexNotReady("The vector index has not been built yet.")
        vector = self.embedder.embed([query])[0]
        hits = self.index.search(vector, k or self.top_k, law=law)
        return [Retrieved(self.articles[h.id], h.score) for h in hits if h.id in self.articles]

    def get(self, article_id: str) -> Article | None:
        return self.articles.get(article_id)
