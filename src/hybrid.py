"""Hybrid search: BM25 keyword ranks fused with dense-vector ranks by RRF.

Reciprocal rank fusion (Cormack et al., 2009) scores each document by
``sum(1 / (k + rank))`` over the rankings it appears in (ranks start at 1,
k = 60). It needs no score calibration between BM25 and cosine similarity, so
a document both rankers like rises to the top, and one ranker alone still
counts.

Two dense sources use it:

* the agent: bge-m3 vectors in data/files/index.npz (src/rag.py, backend
  ``hybrid``), with queries embedded on Cloudflare Workers AI;
* the browser: multilingual-e5-small vectors in
  frontend/public/search-dense.json (built by scripts/build_dense_index.py),
  with queries embedded in the browser. :class:`DenseIndex` reads that file so
  the Python and TypeScript fusion can be checked against the same fixtures
  (tests/data/hybrid_cases.json).

With no vectors or no query embedder, search falls back to BM25 alone.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from functools import cmp_to_key
from pathlib import Path
from typing import Sequence

import numpy as np

RRF_K = 60
# How deep each ranking goes before fusion.
DEPTH = 50
TIE = 1e-9
DENSE_FORMAT = 1


def by_score(a: tuple[int, float], b: tuple[int, float]) -> int:
    """(position, score) pairs: higher score first; near-equal scores (float sums may
    differ in the last bit between Python and the browser) go to the lower position.
    search.ts sorts the same way."""
    if abs(a[1] - b[1]) > TIE * max(1.0, abs(a[1])):
        return -1 if a[1] > b[1] else 1
    return a[0] - b[0]


def rrf(rankings: Sequence[Sequence[str]], k: int = RRF_K, order: dict[str, int] | None = None) -> list[tuple[str, float]]:
    """Fuse ranked id lists. Ties go to the id earlier in ``order`` (default: first seen)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, id_ in enumerate(ranking, start=1):
            scores[id_] = scores.get(id_, 0.0) + 1.0 / (k + rank)
    if order is None:
        order = {id_: i for i, id_ in enumerate(scores)}  # first seen
    ranked = sorted(((order.get(id_, len(order)), s, id_) for id_, s in scores.items()), key=cmp_to_key(lambda a, b: by_score(a[:2], b[:2])))
    return [(id_, s) for _, s, id_ in ranked]


@dataclass
class DenseHit:
    id: str
    law: str
    score: float


class DenseIndex:
    """int8 vectors for the browser (search-dense.json), read in Python for parity and checks.

    A row is an article or a sub-chunk of a long one (src/chunking.py). ``parents``
    names each row's article (default: the row id); search scores an article by its
    best row and returns article ids.
    """

    def __init__(self, ids: list[str], laws: list[str], vectors: np.ndarray, meta: dict, parents: list[str] | None = None) -> None:
        parents = list(parents) if parents is not None else list(ids)
        if not (len(ids) == len(laws) == len(vectors) == len(parents)):
            raise ValueError("ids, laws, parents and vectors must have the same length")
        self.ids = list(ids)
        self.parents = parents
        self.laws = list(laws)
        self.vectors = np.asarray(vectors, dtype=np.int8)
        self.meta = meta
        self._norms = [float(np.sqrt(sum(int(x) * int(x) for x in row))) for row in self.vectors]

    @property
    def dimensions(self) -> int:
        return int(self.vectors.shape[1])

    @classmethod
    def from_dict(cls, d: dict) -> "DenseIndex":
        if d.get("version") != DENSE_FORMAT:
            raise ValueError(f"Unsupported dense index version {d.get('version')}")
        raw = np.frombuffer(base64.b64decode(d["vectors"]), dtype=np.int8)
        vectors = raw.reshape(len(d["ids"]), d["dimensions"])
        meta = {k: v for k, v in d.items() if k not in ("ids", "laws", "vectors", "parents")}
        return cls(d["ids"], d["laws"], vectors, meta, d.get("parents"))

    @classmethod
    def load(cls, path: str | Path) -> "DenseIndex":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def to_dict(self) -> dict:
        return {
            **self.meta,
            "version": DENSE_FORMAT,
            "dimensions": self.dimensions,
            "ids": self.ids,
            "laws": self.laws,
            **({"parents": self.parents} if self.parents != self.ids else {}),
            "vectors": base64.b64encode(self.vectors.tobytes()).decode("ascii"),
        }

    def search(self, query: Sequence[float], k: int = DEPTH, law: str | None = None) -> list[DenseHit]:
        """Articles ranked by their best row's cosine. Ties go to the article whose first row is earlier."""
        q = np.asarray(query, dtype=np.float64).reshape(-1)
        if q.shape[0] != self.dimensions:
            raise ValueError(f"Query has {q.shape[0]} dimensions, index has {self.dimensions}")
        n = float(np.linalg.norm(q))
        if n == 0:
            return []
        scores = [float(np.dot(self.vectors[i].astype(np.float64), q)) / (n * self._norms[i]) if self._norms[i] else 0.0 for i in range(len(self.ids))]
        best: dict[str, tuple[int, float]] = {}  # parent -> (first row, best score)
        for i in range(len(self.ids)):
            if law is not None and self.laws[i] != law:
                continue
            p = self.parents[i]
            if p not in best:
                best[p] = (i, scores[i])
            elif scores[i] > best[p][1]:
                best[p] = (best[p][0], scores[i])
        rows = sorted(best.values(), key=cmp_to_key(by_score))
        return [DenseHit(self.parents[i], self.laws[i], s) for i, s in rows[:k]]


def quantize(vectors: np.ndarray) -> np.ndarray:
    """Scale each row so its largest component is ±127 and store it as int8.

    Only directions matter for cosine similarity, so per-row scaling keeps
    every row's full int8 range (unit vectors × 127 would leave ~10 levels
    for 384-dimensional embeddings)."""
    m = np.asarray(vectors, dtype=np.float64)
    peak = np.abs(m).max(axis=1, keepdims=True)
    return np.clip(np.rint(m / np.where(peak == 0, 1, peak) * 127), -127, 127).astype(np.int8)


def fuse(lexical_ids: Sequence[str], dense_ids: Sequence[str], k: int, order: dict[str, int] | None = None) -> list[tuple[str, float]]:
    """RRF of a BM25 ranking and a dense ranking, top ``k``."""
    return rrf([lexical_ids, dense_ids], order=order)[:k]


def hybrid_search(lexical, dense: DenseIndex | None, query: str, query_vector: Sequence[float] | None, k: int = 5, law: str | None = None) -> list[tuple[str, float]]:
    """BM25 fused with dense ranks; BM25 alone (its own scores) when vectors or the query vector are missing.

    ``lexical`` is a :class:`src.lexical.LexicalIndex`. frontend/src/lib/hybrid.ts is the browser twin.
    """
    if dense is None or query_vector is None:
        return [(h.id, h.score) for h in lexical.search(query, k, law=law)]
    lex = [h.id for h in lexical.search(query, DEPTH, law=law)]
    den = [h.id for h in dense.search(query_vector, DEPTH, law=law)]
    return fuse(lex, den, k, order=lexical.position)
