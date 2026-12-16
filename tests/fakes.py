import hashlib

import numpy as np


class FakeEmbedder:
    """Deterministic bag-of-words embedder: no network, similar texts get similar vectors."""

    model = "fake-bge-m3"
    dimensions = 256

    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.append(list(texts))
        out = np.zeros((len(texts), self.dimensions), dtype=np.float32)
        for i, t in enumerate(texts):
            for word in t.split():
                h = int(hashlib.md5(word.encode()).hexdigest(), 16)
                out[i, h % self.dimensions] += 1
        return out
