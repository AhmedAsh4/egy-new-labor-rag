"""LaborRAG's interface over HTTP: the agent asks the retrieval service to search.

Used by the agent container when ``RETRIEVAL_URL`` is set (compose.yaml sets it
to http://retrieval:8001). Article texts are still read locally from the chunk
files (a few MB) because the tools quote them and the API resolves citations;
only searching, and so the BM25 index and the e5 model, live in the other
container.

The optional query rewriter runs here, next to the LLM key, and its formal
Arabic text is sent as ``keyword_query``; the service never needs the key.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from src.abstain import Signals
from src.corpus import LAW_ID, Article, load_chunks
from src.rag import DEFAULT_CHUNKS, TOP_K, IndexNotReady, Retrieved

logger = logging.getLogger(__name__)

TIMEOUT_S = 10.0
RETRIES = 2  # extra tries on a busy (429) or unreachable service
BACKOFF_S = 0.5


class RetrievalUnavailable(IndexNotReady):
    """The retrieval service did not answer; the API turns this into a 503."""


class RemoteRAG:
    def __init__(
        self,
        url: str,
        chunks_files: str | Path | list[str | Path] = DEFAULT_CHUNKS,
        top_k: int = TOP_K,
        rewriter: Callable[[str], str] | None = None,
        timeout_s: float = TIMEOUT_S,
        opener: Callable = urllib.request.urlopen,
    ) -> None:
        paths = [chunks_files] if isinstance(chunks_files, (str, Path)) else list(chunks_files)
        loaded = [a for p in paths if Path(p).exists() for a in load_chunks(p)]
        if not loaded:
            raise FileNotFoundError(f"No chunk files found in {paths}")
        self.articles: dict[str, Article] = {a.id: a for a in loaded}
        self.laws = sorted({a.law for a in loaded})
        self.url = url.rstrip("/")
        self.top_k = top_k
        self.rewriter = rewriter
        self.timeout_s = timeout_s
        self._open = opener
        self.backend = "remote"
        self.mode: str | None = None  # what the service last reported: hybrid or bm25

    @property
    def ready(self) -> bool:
        return True  # failures surface per request as RetrievalUnavailable

    def get(self, article_id: str) -> Article | None:
        return self.articles.get(article_id)

    def keyword_query(self, query: str) -> str:
        if self.rewriter is None:
            return query
        rewritten = self.rewriter(query)
        return query if rewritten == query else f"{rewritten} {query}"

    def retrieve(self, query: str, k: int | None = None, law: str | None = LAW_ID) -> list[Retrieved]:
        return self.retrieve_with_signals(query, k, law)[0]

    def retrieve_with_signals(self, query: str, k: int | None = None, law: str | None = LAW_ID) -> tuple[list[Retrieved], Signals]:
        body: dict = {"query": query[:500], "k": k or self.top_k, "law": law}
        kw = self.keyword_query(query)
        if kw != query:
            body["keyword_query"] = kw[:1000]
        data = self._post("/search", body)
        self.mode = data.get("mode")
        hits = [Retrieved(self.articles[r["id"]], float(r["score"])) for r in data["results"] if r["id"] in self.articles]
        return hits, Signals(float(data["keyword_confidence"]), data.get("dense_top"))

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        for attempt in range(RETRIES + 1):
            try:
                with self._open(req, timeout=self.timeout_s) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == RETRIES:
                    raise RetrievalUnavailable(f"Search service answered {e.code}") from e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == RETRIES:
                    raise RetrievalUnavailable(f"Search service unreachable: {e}") from e
            time.sleep(BACKOFF_S * (attempt + 1))
        raise RetrievalUnavailable("unreachable")  # pragma: no cover
