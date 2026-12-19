"""Keyword search (BM25) over the labour laws: no model, no API key.

The same index runs in two places:

* here, for the agent's ``search_law`` tool when no Cloudflare keys are set
  (``src/rag.py`` picks the backend), built in memory from the chunk files;
* in the browser: ``scripts/build_search_index.py`` writes it to
  ``frontend/public/search-index.json`` and ``frontend/src/lib/search.ts``
  scores queries against it.

Both sides must tokenize identically, so the rules are kept short and spelled
out: ``tests/data/search_cases.json`` holds queries with the ids Python ranks
first, and the frontend test checks it gets the same.

Normalisation: NFKC, drop diacritics and tatweel, unify alef/hamza forms,
ى→ي, ة→ه, Arabic-Indic digits → ASCII, Latin lowercase. Tokens are runs of
Arabic letters or ASCII letters/digits. Stemming is the "light10" stemmer
(Larkey et al.): strip a leading و, one article prefix, then common suffixes.
"""

from __future__ import annotations

import math
import re
from functools import cmp_to_key
import unicodedata
from collections import Counter
from dataclasses import dataclass

from src.corpus import Article

FORMAT_VERSION = 1
K1 = 1.2
B = 0.75

_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")  # harakat, superscript alef, tatweel
_CHAR_MAP = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ی": "ي",
        "ئ": "ي",
        "ؤ": "و",
        "ة": "ه",
        "ک": "ك",
        **{chr(0x0660 + i): str(i) for i in range(10)},
        **{chr(0x06F0 + i): str(i) for i in range(10)},
    }
)
_TOKEN = re.compile("[\u0621-\u064a]+|[a-z0-9]+")

PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")
SUFFIXES = ("ها", "ان", "ات", "ون", "ين", "يه", "ه", "ي")

_STOPWORDS_RAW = (
    """
    في من على الي الى عن او و ف ما لا لم لن ان اذا اذ هذا هذه ذلك تلك التي الذي الذين اللذين كل مع بعد قبل عند
    به بها له لها لهم هو هي هم كان كانت يكون تكون قد ثم حتى بين غير ايه ازاي ليه امتي فين اللي دي ده انا انت
    """.split()
)


def normalize_search(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = _DIACRITICS.sub("", text)
    return text.translate(_CHAR_MAP)


STOPWORDS = frozenset(normalize_search(w) for w in _STOPWORDS_RAW)
# Particles that take an attached pronoun (فيها, منه, عليه, كلها, غيره, انها): those forms are function words too.
PRONOUN_HOSTS = frozenset(normalize_search(w) for w in "في من عن على الى مع كل غير بين ان كان عند بعد قبل لدى".split())
PRONOUN_SUFFIXES = ("هما", "هم", "هن", "ها", "ه")


def is_stopword(token: str) -> bool:
    """A stopword, possibly with a leading و/ف and, after a particle, an attached pronoun.

    Checked on the word itself, never on its stem: stems of content words can
    equal a stopword (هيئة -> هييه -> هي, مائة -> مايه -> ما, الفئات -> في).
    """
    if token in STOPWORDS:
        return True
    if len(token) >= 3 and token[0] in "وف" and token[1:] in STOPWORDS:
        return True
    for t in (token, token[1:] if len(token) >= 4 and token[0] in "وف" else None):
        if t is None:
            continue
        for p in PRONOUN_SUFFIXES:
            if t.endswith(p) and t[: -len(p)] in PRONOUN_HOSTS:
                return True
    return False


def stem(token: str) -> str:
    if token.isascii():
        return token
    if len(token) >= 4 and token.startswith("و"):
        token = token[1:]
    for p in PREFIXES:
        if token.startswith(p) and len(token) - len(p) >= 2:
            token = token[len(p) :]
            break
    for s in SUFFIXES:
        if token.endswith(s) and len(token) - len(s) >= 2:
            token = token[: -len(s)]
    return token


def tokenize(text: str) -> list[str]:
    out = []
    for tok in _TOKEN.findall(normalize_search(text)):
        if is_stopword(tok):
            continue
        s = stem(tok)
        if s:
            out.append(s)
    return out


def document_text(a: Article) -> str:
    return "\n".join([a.label_ar, a.label_en, *a.sections, a.content])


TIE = 1e-9


def _by_score(a: tuple[int, float], b: tuple[int, float]) -> int:
    """Higher score first; near-equal scores (log() may differ in the last bit
    between Python and the browser) fall back to article order. search.ts sorts the same way."""
    if abs(a[1] - b[1]) > TIE * max(1.0, abs(a[1])):
        return -1 if a[1] > b[1] else 1
    return a[0] - b[0]


@dataclass
class LexicalHit:
    id: str
    law: str
    score: float


class LexicalIndex:
    """BM25 over article texts. Small enough to build at start-up (576 articles in ~0.1 s)."""

    def __init__(self, articles: list[Article]) -> None:
        self.ids = [a.id for a in articles]
        self.laws = [a.law for a in articles]
        self.position = {id_: i for i, id_ in enumerate(self.ids)}
        self.lengths: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for i, a in enumerate(articles):
            counts = Counter(tokenize(document_text(a)))
            self.lengths.append(sum(counts.values()))
            for term in sorted(counts):
                self.postings.setdefault(term, []).append((i, counts[term]))
        self.avgdl = sum(self.lengths) / len(self.lengths) if self.lengths else 0.0

    def __len__(self) -> int:
        return len(self.ids)

    def idf(self, term: str) -> float:
        n = len(self.postings.get(term, ()))
        return math.log(1 + (len(self.ids) - n + 0.5) / (n + 0.5))

    def scores(self, query: str, law: str | None = None) -> dict[int, float]:
        scores: dict[int, float] = {}
        for term in dict.fromkeys(tokenize(query)):  # each query term once, in order
            idf = self.idf(term)
            for doc, tf in self.postings.get(term, ()):
                if law is not None and self.laws[doc] != law:
                    continue
                norm = K1 * (1 - B + B * self.lengths[doc] / self.avgdl)
                scores[doc] = scores.get(doc, 0.0) + idf * tf * (K1 + 1) / (tf + norm)
        return scores

    def search(self, query: str, k: int = 5, law: str | None = None) -> list[LexicalHit]:
        scored = self.scores(query, law)
        top = sorted(scored.items(), key=cmp_to_key(_by_score))[:k]
        return [LexicalHit(self.ids[i], self.laws[i], s) for i, s in top]

    def to_json_dict(self, articles: list[Article], fingerprint: str) -> dict:
        """The browser's copy: postings plus what the UI shows for each article."""
        return {
            "version": FORMAT_VERSION,
            "fingerprint": fingerprint,
            "k1": K1,
            "b": B,
            "avgdl": self.avgdl,
            "docs": [
                {
                    "id": a.id,
                    "law": a.law,
                    "kind": a.kind,
                    "number": a.number,
                    "label_ar": a.label_ar,
                    "label_en": a.label_en,
                    "sections": a.sections,
                    "text": a.content,
                    "len": n,
                }
                for a, n in zip(articles, self.lengths)
            ],
            "terms": {t: [x for pair in p for x in pair] for t, p in sorted(self.postings.items())},
        }
