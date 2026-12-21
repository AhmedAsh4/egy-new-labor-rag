"""Split long articles into overlapping sub-chunks for a dense embedder.

multilingual-e5-small reads at most 512 tokens, so the tail of a long article
(art. 1's definitions run past 1,200 words) never reaches its vector. Each
article whose embedding text is over the budget becomes several windows of
words that overlap a little; every window repeats the article's label and
headings, and keeps the parent's id so search results dedupe back to the
article (src/hybrid.py, frontend/src/lib/hybrid.ts) and citations stay
"[Article 1]".

Token counts come from the embedder's own tokenizer when there is one
(scripts/build_dense_index.py); :func:`approx_tokens` is a stand-in for tests
and offline builds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from src.corpus import Article

MAX_TOKENS = 512
OVERLAP_TOKENS = 64

TokenCounter = Callable[[str], int]


def approx_tokens(text: str) -> int:
    """Rough sentencepiece count for Arabic: about one token per four letters, at least one per word."""
    return sum(1 + len(w) // 4 for w in text.split())


@dataclass(frozen=True)
class Chunk:
    id: str
    parent: str
    law: str
    text: str


def _head(a: Article) -> str:
    return " - ".join([a.label_ar, *a.sections])


def split_article(a: Article, count: TokenCounter = approx_tokens, max_tokens: int = MAX_TOKENS, overlap: int = OVERLAP_TOKENS, prefix: str = "") -> list[Chunk]:
    """One chunk if the article fits; otherwise windows of whole words, ids "<parent>#1", "#2", ...

    ``max_tokens`` covers the prefix (e.g. "passage: "), the head and the window; leave room for the
    tokenizer's special tokens when choosing it.
    """
    head = _head(a)
    full = f"{head}\n{a.content}"
    if count(prefix + full) <= max_tokens:
        return [Chunk(a.id, a.id, a.law, full)]
    budget = max_tokens - count(prefix + head + "\n")
    if budget <= overlap:
        raise ValueError(f"max_tokens={max_tokens} leaves no room for the text of article {a.id}")
    words = a.content.split()
    sizes = [count(w) for w in words]
    chunks: list[Chunk] = []
    start = 0
    while start < len(words):
        end, used = start, 0
        while end < len(words) and (used + sizes[end] <= budget or end == start):
            used += sizes[end]
            end += 1
        chunks.append(Chunk(f"{a.id}#{len(chunks) + 1}", a.id, a.law, f"{head}\n{' '.join(words[start:end])}"))
        if end >= len(words):
            break
        # step back so the next window starts with about `overlap` tokens of this one
        back, nxt = 0, end
        while nxt > start + 1 and back + sizes[nxt - 1] <= overlap:
            nxt -= 1
            back += sizes[nxt]
        start = nxt
    return chunks


def split_all(articles: list[Article], count: TokenCounter = approx_tokens, max_tokens: int = MAX_TOKENS, overlap: int = OVERLAP_TOKENS, prefix: str = "") -> list[Chunk]:
    return [c for a in articles for c in split_article(a, count, max_tokens, overlap, prefix)]
