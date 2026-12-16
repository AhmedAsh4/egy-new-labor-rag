"""Map Law 14/2025 articles to their Law 12/2003 counterparts.

Two stages:

1. **Similarity.** For each new article, the closest old articles by bge-m3
   cosine similarity (from the shared vector index) become candidates.
2. **LLM check.** A chat model reads the new article and the candidates and
   says which one (if any) it replaces, and whether the text is the same,
   amended or new. Its choice must be one of the candidates.

Without a chat model the mapping keeps the top candidate and marks the pair
``unverified``, but only if its similarity reaches ``MIN_SIMILARITY``; below
that the new article is left ``unpaired`` (old_id null, candidates kept for
review). With a chat model the threshold is not applied: the model judges every
candidate set. Every pair starts with ``checked_by_hand: false``.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from src.corpus import LAW_ID, OLD_LAW_ID, Article
from src.vector_index import VectorIndex

RELATIONS = ("same", "amended", "new", "unverified", "unpaired")
K_CANDIDATES = 3
# Cosine similarity (bge-m3) needed to pair articles without an LLM check.
# Provisional: bge-m3 scores between Arabic texts on the same legal subject
# usually sit well above 0.6, while unrelated passages from the same domain
# (both are labour law) tend to land around 0.4-0.55. 0.6 keeps the likely
# pairs and leaves borderline ones for review. Re-tune it once real scores
# exist: look at the score distribution of the hand-checked pairs.
MIN_SIMILARITY = 0.6

JUDGE_PROMPT = """You compare Egyptian labour law articles.
New article (Law 14/2025, {new_label}):
{new_text}

Candidate articles from the old law (Law 12/2003):
{candidates}

Which candidate does the new article replace? Answer with JSON only:
{{"match": "<candidate id or null>", "relation": "same" | "amended" | "new",
  "summary_ar": "<one sentence in Arabic on what changed>",
  "summary_en": "<one sentence in English on what changed>",
  "confidence": <0 to 1>}}
- "same": the old article says the same thing (renumbering or wording only).
- "amended": same subject, but rules, figures or conditions changed.
- "new": no candidate covers this subject; use "match": null.
"""


@dataclass
class Candidate:
    id: str
    number: int
    score: float


@dataclass
class Pair:
    new_id: str
    new_number: int
    old_id: str | None
    old_number: int | None
    relation: str
    similarity: float | None
    candidates: list[Candidate]
    summary_ar: str = ""
    summary_en: str = ""
    confidence: float | None = None
    method: str = "embedding-only"
    checked_by_hand: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Mapping:
    pairs: list[Pair]
    removed_old: list[str]
    meta: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(
            {"meta": self.meta, "pairs": [p.to_dict() for p in self.pairs], "removed_old": self.removed_old},
            ensure_ascii=False,
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> "Mapping":
        d = json.loads(text)
        pairs = [Pair(**{**p, "candidates": [Candidate(**c) for c in p["candidates"]]}) for p in d["pairs"]]
        return cls(pairs, d.get("removed_old", []), d.get("meta", {}))

    def by_new(self, new_id: str) -> Pair | None:
        return next((p for p in self.pairs if p.new_id == new_id), None)

    def by_old(self, old_id: str) -> list[Pair]:
        return [p for p in self.pairs if p.old_id == old_id]


def parse_judgement(text: str, candidate_ids: list[str]) -> dict[str, Any] | None:
    """Pull the JSON object out of the model's reply; None if it is unusable."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    match = d.get("match")
    if match in ("null", ""):
        match = None
    relation = d.get("relation")
    if relation not in ("same", "amended", "new"):
        return None
    if relation == "new":
        match = None
    elif match not in candidate_ids:
        return None
    try:
        confidence = float(d.get("confidence")) if d.get("confidence") is not None else None
    except (TypeError, ValueError):
        confidence = None
    return {
        "match": match,
        "relation": relation,
        "summary_ar": str(d.get("summary_ar", "")),
        "summary_en": str(d.get("summary_en", "")),
        "confidence": confidence,
    }


def build_mapping(
    articles: dict[str, Article],
    index: VectorIndex,
    llm: Any | None = None,
    k: int = K_CANDIDATES,
    min_similarity: float = MIN_SIMILARITY,
) -> Mapping:
    """Map every Law 14/2025 article (enactment articles excluded) to the old law."""
    new_articles = [a for a in articles.values() if a.law == LAW_ID and a.kind == "article"]
    pairs: list[Pair] = []
    for a in sorted(new_articles, key=lambda x: x.number):
        # Enactment articles of the old law are not counterparts: search a little wider, keep articles only.
        hits = index.search(index.vector(a.id), k + 10, law=OLD_LAW_ID)
        cands = [
            Candidate(h.id, articles[h.id].number, round(h.score, 4))
            for h in hits
            if h.id in articles and articles[h.id].kind == "article"
        ][:k]
        pair = Pair(
            new_id=a.id,
            new_number=a.number,
            old_id=cands[0].id if cands else None,
            old_number=cands[0].number if cands else None,
            relation="unverified" if cands else "new",
            similarity=cands[0].score if cands else None,
            candidates=cands,
        )
        if llm is not None and cands:
            prompt = JUDGE_PROMPT.format(
                new_label=a.label_en,
                new_text=a.content,
                candidates="\n\n".join(f"[{c.id}] {articles[c.id].label_en}:\n{articles[c.id].content}" for c in cands),
            )
            reply = llm.invoke(prompt)
            verdict = parse_judgement(getattr(reply, "content", str(reply)), [c.id for c in cands])
            if verdict:
                chosen = next((c for c in cands if c.id == verdict["match"]), None)
                pair.old_id = chosen.id if chosen else None
                pair.old_number = chosen.number if chosen else None
                pair.similarity = chosen.score if chosen else None
                pair.relation = verdict["relation"]
                pair.summary_ar = verdict["summary_ar"]
                pair.summary_en = verdict["summary_en"]
                pair.confidence = verdict["confidence"]
                pair.method = "embedding+llm"
        if llm is None and cands and cands[0].score < min_similarity:
            pair.old_id = pair.old_number = pair.similarity = None
            pair.relation = "unpaired"
        pairs.append(pair)

    matched = {p.old_id for p in pairs if p.old_id}
    old_left = [a for a in articles.values() if a.law == OLD_LAW_ID and a.kind == "article" and a.id not in matched]
    removed = [a.id for a in sorted(old_left, key=lambda a: a.number)]
    meta = {
        "embedding_model": index.model,
        "candidates_per_article": k,
        "llm_checked": llm is not None,
        "min_similarity": None if llm is not None else min_similarity,
    }
    return Mapping(pairs, removed, meta)


def diff_segments(old_text: str, new_text: str) -> list[dict[str, str]]:
    """Word-level diff as segments: same / del (only in old) / ins (only in new)."""
    old_words, new_words = old_text.split(), new_text.split()
    out: list[dict[str, str]] = []

    def push(kind: str, words: list[str]) -> None:
        if not words:
            return
        text = " ".join(words)
        if out and out[-1]["kind"] == kind:
            out[-1]["text"] += " " + text
        else:
            out.append({"kind": kind, "text": text})

    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old_words, b=new_words, autojunk=False).get_opcodes():
        if op == "equal":
            push("same", old_words[i1:i2])
        else:
            push("del", old_words[i1:i2])
            push("ins", new_words[j1:j2])
    return out
