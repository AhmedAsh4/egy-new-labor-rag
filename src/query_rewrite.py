"""Optional: rewrite dialect or English questions into formal Arabic search terms.

Keyword search (BM25) only matches words that appear in the law, and the law is
written in formal Arabic: "ازاي آخد إجازتي" or "annual leave" find little. When
``QUERY_REWRITE=1`` (and an LLM key is set) the agent asks the chat model for
the law's own terms before searching. Dense search still sees the original
question; BM25 sees the rewrite plus the original.

Any failure (no key, timeout, an empty or odd reply) falls back to the raw
query, so search never breaks because of this step.
"""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from typing import Any, Callable

logger = logging.getLogger(__name__)

PROMPT = """Rewrite the user's question as a short search query in formal Modern Standard Arabic, using the terms Egyptian Labour Law No. 14 of 2025 itself would use (e.g. "الإجازة السنوية", "مهلة الإخطار", "الأجر الإضافي", "إنهاء عقد العمل", "مكافأة نهاية الخدمة").
- Keep numbers, ages and amounts.
- Do not answer the question or add facts; output only the query, on one line, with no quotes or explanation."""

# Egyptian-dialect words that rarely appear in the law's text.
DIALECT = re.compile(r"(?<![\u0621-\u064a])(ازاي|إزاي|ايه|إيه|ليه|فين|امتى|إمتى|عايز|عاوز|عايزة|اللي|بتاع|بتاعت|دلوقتي|مش|ينفع|هو انا|كام|بيقول|اتفصلت|اترفدت|رفدوني|شغل|شغلي|الشغل)(?![\u0621-\u064a])")
MAX_LEN = 300

Rewriter = Callable[[str], str]


def needs_rewrite(query: str) -> bool:
    """True for questions that are mostly non-Arabic or use Egyptian dialect words."""
    letters = [c for c in query if c.isalpha()]
    if not letters:
        return False
    arabic = sum("\u0600" <= c <= "\u06ff" for c in letters) / len(letters)
    return arabic < 0.5 or bool(DIALECT.search(query))


def _clean(reply: str) -> str | None:
    line = next((x.strip(" \"'«»`") for x in reply.strip().splitlines() if x.strip()), "")
    if not line or len(line) > MAX_LEN or not re.search("[\u0621-\u064a]", line):
        return None
    return line


class QueryRewriter:
    """Callable: query -> formal Arabic query (or the query itself on any failure). Results are cached."""

    def __init__(self, model: Any, only_when_needed: bool = True) -> None:
        self.model = model
        self.only_when_needed = only_when_needed
        self._cached = lru_cache(maxsize=512)(self._rewrite)

    def __call__(self, query: str) -> str:
        if self.only_when_needed and not needs_rewrite(query):
            return query
        return self._cached(query)

    def _rewrite(self, query: str) -> str:
        try:
            reply = self.model.invoke([("system", PROMPT), ("human", query)])
            text = reply.content if isinstance(reply.content, str) else str(reply.content)
        except Exception as e:  # noqa: BLE001 - any model failure means "search the raw query"
            logger.warning("Query rewrite failed, searching the raw query: %s", e)
            return query
        cleaned = _clean(text)
        if cleaned is None:
            logger.warning("Query rewrite returned nothing usable, searching the raw query.")
            return query
        return cleaned


def rewrite_enabled() -> bool:
    return (os.environ.get("QUERY_REWRITE") or "").strip().lower() in ("1", "true", "yes", "on")


def rewriter_from_env() -> QueryRewriter | None:
    """A rewriter when QUERY_REWRITE is on and an LLM key is set; otherwise None (raw queries)."""
    if not rewrite_enabled():
        return None
    from src.llm import LLMNotConfigured, make_chat_model

    try:
        return QueryRewriter(make_chat_model())
    except LLMNotConfigured:
        logger.warning("QUERY_REWRITE is on but no LLM key is set; searching raw queries.")
        return None
