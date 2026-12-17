"""A small exact vector index in NumPy (replaces FAISS).

The corpus is a few hundred articles, so a brute-force dot product over
L2-normalised vectors (cosine similarity) is fast and keeps memory small:
311 × 1024 float16 vectors take about 0.6 MB. Each row records which law it
comes from, so Law 12/2003 can be added to the same index later and searches
can be limited to one law.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FORMAT_VERSION = 1


def _normalize(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    norms = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.where(norms == 0, 1, norms)


def corpus_fingerprint(texts: list[str]) -> str:
    """Hash of the embedded texts, to detect an index built from other chunks."""
    h = hashlib.sha256()
    for t in texts:
        h.update(t.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


@dataclass
class Hit:
    id: str
    law: str
    score: float


class VectorIndex:
    def __init__(self, ids: list[str], laws: list[str], vectors: np.ndarray, model: str, fingerprint: str = "") -> None:
        if not (len(ids) == len(laws) == len(vectors)):
            raise ValueError("ids, laws and vectors must have the same length")
        if len(set(ids)) != len(ids):
            raise ValueError("ids must be unique")
        # float16 halves memory; scores are computed in float32.
        self.vectors = _normalize(vectors).astype(np.float16)
        self.ids = list(ids)
        self._pos = {id_: i for i, id_ in enumerate(self.ids)}
        self.laws = np.asarray(laws)
        self.model = model
        self.fingerprint = fingerprint

    def __len__(self) -> int:
        return len(self.ids)

    @property
    def dimensions(self) -> int:
        return int(self.vectors.shape[1]) if len(self.vectors) else 0

    def vector(self, id: str) -> np.ndarray:
        """The stored (normalised) vector of one row, as float32."""
        return self.vectors[self._pos[id]].astype(np.float32)

    def search(self, query: np.ndarray, k: int = 5, law: str | None = None) -> list[Hit]:
        q = _normalize(np.asarray(query, dtype=np.float32).reshape(-1))
        if q.shape[0] != self.dimensions:
            raise ValueError(f"Query has {q.shape[0]} dimensions, index has {self.dimensions}")
        scores = self.vectors.astype(np.float32) @ q
        if law is not None:
            scores = np.where(self.laws == law, scores, -np.inf)
        k = min(k, int(np.isfinite(scores).sum()))
        if k <= 0:
            return []
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top], kind="stable")]
        return [Hit(id=self.ids[i], law=str(self.laws[i]), score=float(scores[i])) for i in top]

    def save(self, path: str | Path) -> None:
        path = Path(path)
        meta = {
            "format": FORMAT_VERSION,
            "model": self.model,
            "dimensions": self.dimensions,
            "count": len(self),
            "fingerprint": self.fingerprint,
        }
        with path.open("wb") as f:
            np.savez_compressed(f, vectors=self.vectors, ids=np.asarray(self.ids), laws=self.laws, meta=json.dumps(meta))

    @classmethod
    def load(cls, path: str | Path) -> "VectorIndex":
        with np.load(Path(path), allow_pickle=False) as z:
            meta = json.loads(str(z["meta"]))
            if meta.get("format") != FORMAT_VERSION:
                raise ValueError(f"Unsupported index format {meta.get('format')}")
            return cls(
                ids=[str(x) for x in z["ids"]],
                laws=[str(x) for x in z["laws"]],
                vectors=z["vectors"],
                model=meta["model"],
                fingerprint=meta.get("fingerprint", ""),
            )
