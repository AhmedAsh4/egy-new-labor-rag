"""bge-m3 embeddings from Cloudflare Workers AI.

Configuration comes from the environment:

* ``CLOUDFLARE_ACCOUNT_ID``: Cloudflare account that runs Workers AI.
* ``CLOUDFLARE_API_TOKEN``: API token with Workers AI permission.

The same model embeds the corpus (``scripts/build_index.py``) and queries at
request time, so their vectors are comparable.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Protocol

import numpy as np
import requests

MODEL = "@cf/baai/bge-m3"
DIMENSIONS = 1024
API_BASE = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{model}"
# Texts per request. Kept small so one long article cannot push a request past the model's input limit.
BATCH_SIZE = 20
TIMEOUT_S = 60


class Embedder(Protocol):
    model: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """Return a float32 array of shape (len(texts), dimensions)."""
        ...


class EmbeddingError(RuntimeError):
    pass


class MissingCredentials(EmbeddingError):
    pass


class CloudflareEmbedder:
    model = MODEL
    dimensions = DIMENSIONS

    def __init__(
        self,
        account_id: str | None = None,
        api_token: str | None = None,
        session: requests.Session | None = None,
        batch_size: int = BATCH_SIZE,
    ) -> None:
        self.account_id = account_id or os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
        self.api_token = api_token or os.environ.get("CLOUDFLARE_API_TOKEN", "")
        if not self.account_id or not self.api_token:
            raise MissingCredentials("Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to use Workers AI embeddings.")
        self.url = API_BASE.format(account_id=self.account_id, model=MODEL)
        self.session = session or requests.Session()
        self.batch_size = batch_size

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dimensions), dtype=np.float32)
        out = []
        for start in range(0, len(texts), self.batch_size):
            out.append(self._embed_batch(list(texts[start : start + self.batch_size])))
        return np.vstack(out)

    def _embed_batch(self, batch: list[str]) -> np.ndarray:
        try:
            res = self.session.post(
                self.url,
                headers={"Authorization": f"Bearer {self.api_token}"},
                json={"text": batch},
                timeout=TIMEOUT_S,
            )
        except requests.RequestException as e:
            raise EmbeddingError(f"Workers AI request failed: {e}") from e
        if res.status_code != 200:
            raise EmbeddingError(f"Workers AI returned {res.status_code}: {res.text[:300]}")
        body = res.json()
        if not body.get("success", False):
            raise EmbeddingError(f"Workers AI error: {body.get('errors')}")
        data = body.get("result", {}).get("data")
        vectors = np.asarray(data, dtype=np.float32)
        if vectors.shape != (len(batch), self.dimensions):
            raise EmbeddingError(f"Expected shape {(len(batch), self.dimensions)}, got {vectors.shape}")
        return vectors
