"""The API's handlers as plain functions: dict in, (status, dict, headers) out.

``api/function_app.py`` adapts them to Azure Functions HTTP triggers; tests call them directly
with a :class:`src.cloud.store.MemoryStore` and a fake LLM transport, so no Azure is needed.

Routes (all under /api on the Static Web App, same origin as the site, so no CORS):

* ``POST /api/ask``    {"query", "history"?, "law"?} -> answer + citations (rate-limited);
* ``POST /api/search`` {"query", "k"?, "law"?, "keyword_query"?} -> ranked articles;
* ``GET  /api/stats``  -> request metrics for the /stats page;
* ``GET  /api/health`` -> what is configured, without touching the LLM or loading the model.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from src.cloud import answer as answering
from src.cloud import llm, ratelimit, telemetry
from src.cloud.store import StoreUnavailable
from src.corpus import LAW_ID

logger = logging.getLogger(__name__)

MAX_QUESTION = 600  # characters: the chat sends a question of up to 500 plus the situation's title; a pasted document doesn't fit
MAX_HISTORY_TURNS = 6
MAX_HISTORY_CHARS = 3000
MAX_K = 20  # what web/src/lib/remoteSearch.ts may ask for
LAWS = ("14/2025", "12/2003")

Result = tuple[int, dict, dict]


class BadRequest(ValueError):
    pass


def _text(body: dict, name: str, limit: int, required: bool = True) -> str | None:
    v = body.get(name)
    if v is None and not required:
        return None
    if not isinstance(v, str) or not v.strip():
        raise BadRequest(f"{name} must be a non-empty string")
    if len(v) > limit:
        raise BadRequest(f"{name} is longer than {limit} characters")
    return v.strip()


def _law(body: dict) -> str | None:
    law = body.get("law", LAW_ID)
    if law is not None and law not in LAWS:
        raise BadRequest(f"law must be one of {LAWS} or null")
    return law


def _history(body: dict) -> list[dict]:
    h = body.get("history") or []
    if not isinstance(h, list) or len(h) > MAX_HISTORY_TURNS:
        raise BadRequest(f"history must be a list of at most {MAX_HISTORY_TURNS} turns")
    out = []
    for t in h:
        if not isinstance(t, dict) or t.get("role") not in ("user", "assistant") or not isinstance(t.get("content"), str) or not t["content"].strip():
            raise BadRequest("each history turn needs a role (user/assistant) and content")
        out.append({"role": t["role"], "content": t["content"]})
    if sum(len(t["content"]) for t in out) > MAX_HISTORY_CHARS:
        raise BadRequest(f"history is longer than {MAX_HISTORY_CHARS} characters")
    return out


def _citation(a) -> dict:
    return {"id": a.id, "law": a.law, "label_ar": a.label_ar, "label_en": a.label_en}


class Service:
    def __init__(self, store, retriever, chain=None, transport=llm.urllib_transport) -> None:
        self.store = store
        self.retriever = retriever
        self.chain = chain  # None: read the providers from the environment on each call
        self.transport = transport

    def _limited(self, headers: dict, kind: str) -> Result | None:
        if self.store is None:  # never serve without the limiter: it is what protects the free quotas
            return 503, {"detail": "The demo is not configured yet (no database).", "busy": True}, {}
        try:
            v = ratelimit.check(self.store, ratelimit.client_ip(headers), kind)
        except StoreUnavailable as e:
            logger.warning("rate limiter unavailable: %s", e)
            return 503, {"detail": "The demo is busy right now; try again in a minute.", "busy": True}, {"Retry-After": "60"}
        if v.allowed:
            return None
        msg = "You've asked a lot this hour; try again later." if v.reason == "visitor" else "The demo has reached today's free limit; try again tomorrow."
        return 429, {"detail": msg, "limit": v.reason}, {"Retry-After": str(v.retry_after)}

    def ask(self, body: Any, headers: dict) -> Result:
        t0 = time.monotonic()
        status, payload, extra = self._ask(body, headers)
        telemetry.record(
            self.store, "ask", status, (time.monotonic() - t0) * 1000,
            mode=payload.get("mode"), abstained=payload.get("abstained"), provider=payload.get("provider"),
        )
        payload.pop("provider", None)
        return status, payload, extra

    def _ask(self, body: Any, headers: dict) -> Result:
        try:
            if not isinstance(body, dict):
                raise BadRequest("send a JSON object")
            question = _text(body, "query", MAX_QUESTION)
            history = _history(body)
            law = _law(body)
        except BadRequest as e:
            return 400, {"detail": str(e)}, {}
        refused = self._limited(headers, "ask")
        if refused:
            return refused
        hits, signals, mode = self.retriever.search(question, answering.TOP_K, law)
        articles = [self.retriever.articles[i] for i, _ in hits]
        a = answering.answer(question, history, articles, signals.abstain, chain=self.chain, transport=self.transport)
        by_id = {x.id: x for x in articles}
        payload = {
            "answer": a.answer,
            "related_questions": [],  # kept so the existing frontend contract holds
            "citations": [_citation(by_id[i]) for i in a.citations],
            "grounded": a.grounded,
            "abstained": a.abstained,
            "busy": a.busy,
            "mode": mode,
            "provider": a.provider,
        }
        if a.busy:  # failure test 2: an LLM 429 or timeout is a friendly message, not an error page
            return 503, {**payload, "detail": a.answer}, {"Retry-After": "60"}
        return 200, payload, {}

    def search(self, body: Any, headers: dict) -> Result:
        t0 = time.monotonic()
        status, payload, extra = self._search(body, headers)
        telemetry.record(self.store, "search", status, (time.monotonic() - t0) * 1000, mode=payload.get("mode"))
        return status, payload, extra

    def _search(self, body: Any, headers: dict) -> Result:
        try:
            if not isinstance(body, dict):
                raise BadRequest("send a JSON object")
            query = _text(body, "query", MAX_QUESTION)
            kw = _text(body, "keyword_query", MAX_QUESTION * 2, required=False)
            law = _law(body)
            k = body.get("k", 5)
            if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= MAX_K:
                raise BadRequest(f"k must be an integer from 1 to {MAX_K}")
        except BadRequest as e:
            return 400, {"detail": str(e)}, {}
        refused = self._limited(headers, "search")
        if refused:
            return refused
        hits, signals, mode = self.retriever.search(query, k, law, kw)
        arts = self.retriever.articles
        results = [{**_citation(arts[i]), "score": s} for i, s in hits]
        return 200, {"mode": mode, "results": results, "keyword_confidence": signals.keyword, "dense_top": signals.dense, "abstain": signals.abstain}, {}

    def stats(self) -> Result:
        try:
            return 200, telemetry.stats(self.store), {"Cache-Control": "public, max-age=60"}
        except Exception as e:  # noqa: BLE001
            logger.warning("stats failed: %s", e)
            return 503, {"detail": "Stats are unavailable right now."}, {}

    def health(self) -> Result:
        try:
            providers = [p.name for p, _ in llm.chain_from_env()]
        except llm.LLMNotConfigured as e:
            providers, err = [], str(e)
        else:
            err = None
        r = self.retriever
        try:
            from src.onnx_embedder import find_model

            find_model(r.model_dir)
            model_ok = not r.why_not_hybrid
        except (FileNotFoundError, TypeError):
            model_ok = False
        return 200, {
            "status": "healthy",
            # web/src/lib/remoteSearch.ts reads this to decide whether the server does meaning search
            "mode": "hybrid" if model_ok and self.store is not None else "bm25",
            "articles": len(r.articles),
            "corpus_fingerprint": r.fingerprint,
            "dense": "off" if r.why_not_hybrid else ("loaded" if r._embedder is not None else "loads on first question"),
            "why_not_hybrid": r.why_not_hybrid or None,
            "store": "configured" if self.store is not None else "missing",
            "llm_providers": providers,
            "llm_error": err,
        }, {}
