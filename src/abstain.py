"""When should the agent say "the law doesn't cover this"?

BM25 scores are unbounded and RRF scores only encode ranks, so neither says
whether the best hit is any good. The signal used here is keyword coverage:
the share of the question's terms (weighted by idf) that the top article
actually contains. Unknown words count at the highest idf, so a question about
income tax or driving licences, whose key words are not in the labour law,
scores low even if a few generic words ("الأجر", "العامل") match.

Dense search adds a second signal when it ran: the top cosine similarity.
search_law abstains when keyword coverage is under :data:`KEYWORD_THRESHOLD`
and the dense signal (if any) is under :data:`DENSE_THRESHOLD`.

Thresholds come from scripts/eval_retrieval.py on eval/questions.json, using
formal-Arabic queries (the agent is told to search in formal Arabic). The
keyword threshold keeps 95%+ of the 30 answerable formal questions; at that
level it rejects only 2 of 8 unanswerable ones, because questions on tax,
nationality or driving licences share generic legal words with the labour law.
So the gate only catches clearly off-topic searches, and the prompt still tells
the model to say when the results do not cover the question. The eval set is a
small draft, so this is provisional; the dense threshold is a placeholder until
the dense vectors are built and the eval reruns.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.lexical import LexicalIndex, tokenize

# Tuned by scripts/eval_retrieval.py (eval set v1, draft labels): provisional.
KEYWORD_THRESHOLD = 0.37
# e5-small top cosines cluster in 0.75-0.91 and barely separate the classes (eval set v1, measured
# with the 8-bit ONNX model): unanswerable formal queries reach 0.867, formal answerable ones start
# at 0.853. So only a very strong semantic match (>= 0.87) overrides weak keyword coverage; below
# it the keyword cut decides. Provisional, like the keyword threshold.
DENSE_THRESHOLD = 0.87


def confidence(lexical: LexicalIndex, query: str, law: str | None = None) -> float:
    """idf-weighted share of the query's terms found in the top BM25 article (0 to 1)."""
    terms = sorted(set(tokenize(query)))
    if not terms:
        return 0.0
    hits = lexical.search(query, 1, law=law)
    if not hits:
        return 0.0
    top = lexical.position[hits[0].id]
    max_idf = lexical.idf("\0unknown")
    total = matched = 0.0
    for t in terms:
        postings = lexical.postings.get(t)
        w = lexical.idf(t) if postings else max_idf
        total += w
        if postings and any(doc == top for doc, _ in postings):
            matched += w
    return matched / total if total else 0.0


def should_abstain(keyword_conf: float, dense_top: float | None = None) -> bool:
    if keyword_conf >= KEYWORD_THRESHOLD:
        return False
    return dense_top is None or dense_top < DENSE_THRESHOLD


MIN_KEPT = 0.95


@dataclass
class Signals:
    """How well the best hit matches, for the abstention gate."""

    keyword: float  # idf-weighted share of query terms in the top BM25 article
    dense: float | None = None  # top cosine similarity, when dense search ran

    @property
    def abstain(self) -> bool:
        return should_abstain(self.keyword, self.dense)


def tune_threshold(answerable: list[float], unanswerable: list[float], min_kept: float = MIN_KEPT) -> dict:
    """The highest cut that still keeps ``min_kept`` of the answerable questions.

    A wrong refusal costs more than a weak answer the model can still qualify
    (its prompt tells it to say when the law does not cover a question), so the
    gate is tuned for recall on answerable questions first.
    """
    candidates = sorted({0.0, *answerable, *unanswerable})
    best = None
    for t in candidates:
        kept = sum(c >= t for c in answerable) / len(answerable) if answerable else 1.0
        if kept < min_kept:
            break
        rejected = sum(c < t for c in unanswerable) / len(unanswerable) if unanswerable else 0.0
        best = {"threshold": t, "answerable_kept": kept, "unanswerable_rejected": rejected, "balanced_accuracy": (kept + rejected) / 2}
    return best
