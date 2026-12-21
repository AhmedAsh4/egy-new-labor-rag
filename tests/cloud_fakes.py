"""Offline stand-ins for the Azure deployment's tests: a hashing embedder and a scripted LLM."""

from __future__ import annotations

import hashlib
import re

import numpy as np

DIMS = 64


class HashEmbedder:
    """Bag of word hashes, L2-normalised: texts sharing words get close vectors. No model needed."""

    name = "hash-embedder"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(DIMS, dtype=np.float32)
        for w in re.findall(r"\w+", text):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIMS] += 1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    # the API side (CloudRetriever) calls embed([query]) and indexes [0]
    def embed(self, texts):
        return np.stack([self._vec(t) for t in texts])

    # the ingest side
    def count(self, text: str) -> int:
        return len(text.split())


class DocEmbedder(HashEmbedder):
    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts):
        self.calls += len(texts)
        return [self._vec(t).tolist() for t in texts]


class ScriptedLLM:
    """A transport that replays statuses in order; a 200 cites the first article it was given."""

    def __init__(self, *steps) -> None:
        self.steps = list(steps) or [200]
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, body))
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        if isinstance(step, BaseException):
            raise step
        if step != 200:
            return step, {"error": {"message": "nope"}}
        system = body["messages"][0]["content"]
        cite = re.search(r"Cite as: (\[[^\]]+\])", system).group(1)
        return 200, {"choices": [{"message": {"content": f"The answer is in the law {cite}."}}]}
