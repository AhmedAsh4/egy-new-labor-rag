"""Map Law 14/2025 articles to their Law 12/2003 counterparts.

Two stages:

1. **Candidates.** For each new article, the closest old articles by bge-m3
   cosine similarity (from the shared vector index) become candidates.
   Penalty articles (chapter "الباب الثانى: العقوبات") only pair with old
   penalty articles, and their candidates come from the articles they punish:
   a new penalty article that cites new articles 37 and 48 is matched to the
   old penalty articles that cite the old counterparts of 37 and 48.
2. **LLM check.** A chat model reads the new article and the candidates and
   says which one (if any) it replaces, and whether the text is the same,
   amended or new. Its choice must be one of the candidates.

The LLM only checks the pairs that need it, so the free tier can finish:

* similarity at or above ``CONFIDENT_SIMILARITY`` and no other new article
  scoring higher on the same old article: kept as ``unverified``, no LLM call;
* similarity in ``CHECK_BAND``, a confident score on an old article that a
  better match already took, and every penalty article: checked by the LLM;
* similarity below ``FLOOR_SIMILARITY``: ``unpaired`` (old_id null, candidates
  kept for review).

Without a chat model, pairs below ``MIN_SIMILARITY`` are ``unpaired`` and the
rest ``unverified``. Every pair starts with ``checked_by_hand: false``.

LLM replies can be cached (``cache``/``on_reply``) so a run that stops at a
daily rate limit (``QuotaExhausted``) resumes where it left off.
"""

from __future__ import annotations

import difflib
import json
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from src.corpus import LAW_ID, OLD_LAW_ID, Article, to_int
from src.vector_index import VectorIndex

RELATIONS = ("same", "amended", "new", "unverified", "unpaired")
# method: embedding-only, citations (penalty pair from cited articles),
# embedding+llm or citations+llm (checked by the chat model).
K_CANDIDATES = 3
# Thresholds on bge-m3 cosine similarity, tuned on the first full run
# (298 pairs, Dec 2026) by reading pairs against the law text:
# >= 0.85 nearly always right; 0.78-0.85 right in every sample (7/7);
# 0.70-0.78 right about half the time (3/7); < 0.70 wrong in every sample (6/6),
# mostly articles that are new in Law 14/2025.
MIN_SIMILARITY = 0.78  # without an LLM: pair at or above this, else unpaired
CONFIDENT_SIMILARITY = 0.85  # with an LLM: keep without a check
FLOOR_SIMILARITY = 0.70  # with an LLM: below this, unpaired without a check
CHECK_BAND = (FLOOR_SIMILARITY, CONFIDENT_SIMILARITY)
PENALTY_SECTION = "الباب الثانى: العقوبات"
_DIGITS = "0-9٠-٩"


class QuotaExhausted(RuntimeError):
    """The chat model hit a limit that will not clear soon (e.g. requests per day)."""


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

BATCH_PROMPT = """You compare Egyptian labour law articles. For each item below, a new
article (Law 14/2025) is followed by candidate articles from the old law (Law 12/2003).
Judge each item on its own: which candidate does the new article replace?

{items}

Answer with JSON only, one result per item:
{{"results": [{{"article": "<new article id>", "match": "<candidate id or null>",
  "relation": "same" | "amended" | "new",
  "summary_ar": "<one sentence in Arabic on what changed>",
  "summary_en": "<one sentence in English on what changed>",
  "confidence": <0 to 1>}}]}}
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
    llm_model: str | None = None  # model that gave the verdict, when the LLM checked the pair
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


def parse_judgement(text: str, candidates: list[Any]) -> dict[str, Any] | None:
    """Pull the JSON object out of the model's reply; None if it is unusable."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return _validate(d, candidates) if isinstance(d, dict) else None


def parse_batch(text: str) -> dict[str, dict[str, Any]]:
    """Verdicts of a batched reply, keyed by the new article id they answer (unvalidated)."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}
    items = d.get("results") if isinstance(d, dict) else None
    if not isinstance(items, list):
        return {}
    return {str(i["article"]): i for i in items if isinstance(i, dict) and "article" in i}


def _validate(d: dict[str, Any], candidates: list[Any]) -> dict[str, Any] | None:
    """Check a verdict against the candidates (ids, or Candidate objects).

    A match given by article number ("9", 9, "Article 9") is accepted when it
    names exactly one candidate.
    """
    ids = [c.id if isinstance(c, Candidate) else c for c in candidates]
    match = d.get("match")
    if match in ("null", "", "None", "none"):
        match = None
    relation = str(d.get("relation", "")).strip().lower()
    if relation not in ("same", "amended", "new"):
        return None
    if relation == "new":
        match = None
    elif match is not None and str(match) not in ids:
        digits = re.findall(r"\d+", str(match))
        by_number = [i for i in ids if digits and i.rsplit(":", 1)[-1] == digits[-1]]
        match = by_number[0] if len(by_number) == 1 else None
        if match is None:
            return None
    elif match is None:
        return None
    else:
        match = str(match)
    try:
        confidence = float(d.get("confidence")) if d.get("confidence") is not None else None
    except (TypeError, ValueError):
        confidence = None
    return {
        "match": match,
        "relation": relation,
        "summary_ar": str(d.get("summary_ar") or ""),
        "summary_en": str(d.get("summary_en") or ""),
        "confidence": confidence,
    }


def verdict_schema(pairs: list["Pair"]) -> dict[str, Any]:
    """Strict JSON schema (OpenAI/Groq ``response_format``) for the verdicts on these pairs."""
    cand_ids = sorted({c.id for p in pairs for c in p.candidates})
    verdict = {
        "match": {"type": ["string", "null"], "enum": [*cand_ids, None]},
        "relation": {"type": "string", "enum": ["same", "amended", "new"]},
        "summary_ar": {"type": "string"},
        "summary_en": {"type": "string"},
        "confidence": {"type": "number"},
    }
    if len(pairs) == 1:
        props, name = verdict, "verdict"
    else:
        item = {
            "type": "object",
            "properties": {"article": {"type": "string", "enum": [p.new_id for p in pairs]}, **verdict},
            "required": ["article", *verdict],
            "additionalProperties": False,
        }
        props, name = {"results": {"type": "array", "items": item}}, "verdicts"
    return {
        "type": "json_schema",
        "json_schema": {
            "name": name,
            "strict": True,
            "schema": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False},
        },
    }


def is_penalty(article: Article) -> bool:
    return bool(article.sections) and article.sections[-1] == PENALTY_SECTION


def cited_numbers(text: str) -> list[int]:
    """Article numbers cited in parentheses, e.g. "(٢٧ ، ٨٢/البندين ١ و٢)" -> [27, 82]."""
    out: list[int] = []
    for group in re.findall(r"\(([^()]*)\)", text):
        for part in re.split(r"[،,]", group):
            m = re.match(rf"\s*([{_DIGITS}]+)", part)
            if m:
                n = to_int(m.group(1))
                if n not in out:
                    out.append(n)
    return out


def _cosine(index: VectorIndex, a: str, b: str) -> float:
    return round(float(index.vector(a) @ index.vector(b)), 4)


def _penalty_candidates(
    a: Article, old_penalties: list[Article], new_to_old: dict[int, int], index: VectorIndex, k: int
) -> list[Candidate]:
    """Old penalty articles ranked by how many of the articles they punish match the ones `a` punishes."""
    wanted = {new_to_old[n] for n in cited_numbers(a.content) if n in new_to_old}
    if not wanted:
        return []
    ranked = []
    for o in old_penalties:
        overlap = len(wanted & set(cited_numbers(o.content)))
        if overlap:
            ranked.append((overlap, _cosine(index, a.id, o.id), o))
    ranked.sort(key=lambda t: (-t[0], -t[1]))
    return [Candidate(o.id, o.number, score) for _, score, o in ranked[:k]]


class PacedJudge:
    """Wrap a chat model: space calls out and stop cleanly at a daily limit.

    Waits ``pace`` seconds between calls (Groq's free tier allows a few
    thousand tokens a minute). A short rate limit (429 with a small
    retry-after) is waited out; a daily one, or a wait longer than
    ``max_wait``, raises ``QuotaExhausted``.
    """

    def __init__(self, llm: Any, pace: float = 20.0, max_wait: float = 120.0, retries: int = 3, sleep=time.sleep, clock=time.monotonic):
        self.llm, self.pace, self.max_wait, self.retries = llm, pace, max_wait, retries
        self.sleep, self.clock = sleep, clock
        self._last: float | None = None

    def invoke(self, prompt: str, **kwargs: Any) -> Any:
        for attempt in range(self.retries + 1):
            if self._last is not None:
                wait = self.pace - (self.clock() - self._last)
                if wait > 0:
                    self.sleep(wait)
            self._last = self.clock()
            try:
                return self.llm.invoke(prompt, **kwargs)
            except Exception as e:  # noqa: BLE001 - provider errors differ by client
                if not _is_rate_limit(e):
                    raise
                wait = _retry_after(e)
                if "per day" in str(e).lower() or (wait is not None and wait > self.max_wait) or attempt == self.retries:
                    raise QuotaExhausted(str(e)) from e
                self.sleep(wait + 1.0 if wait is not None else 30.0)  # small margin past the reset
        raise QuotaExhausted("rate limited")  # pragma: no cover


def _is_rate_limit(e: Exception) -> bool:
    status = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    return status == 429 or type(e).__name__ == "RateLimitError" or "rate limit" in str(e).lower()


def _retry_after(e: Exception) -> float | None:
    """Seconds to wait: the retry-after header, else Groq's "try again in 1m2.5s" / "690ms"."""
    headers = getattr(getattr(e, "response", None), "headers", None) or {}
    try:
        value = headers.get("retry-after")
        if value is not None:
            return float(value)
    except (TypeError, ValueError):
        pass
    m = re.search(r"try again in\s+(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)(ms|s))?", str(e))
    if not m or not any(m.groups()):
        return None
    hours, minutes, amount, unit = m.groups()
    seconds = float(amount or 0) / (1000 if unit == "ms" else 1)
    return int(hours or 0) * 3600 + int(minutes or 0) * 60 + seconds


class ModelChain:
    """Several chat models tried in order: when one reaches its limit, the next takes over.

    Each entry is a ``PacedJudge`` (its own pace and limits). Raises
    ``QuotaExhausted`` only when every model is out.
    """

    def __init__(self, judges: list[Any], names: list[str] | None = None, log=print):
        self.judges = list(judges)
        self.names = names or [str(i) for i in range(len(judges))]
        self.current = 0
        self.log = log

    def invoke(self, prompt: str, **kwargs: Any) -> Any:
        while self.current < len(self.judges):
            try:
                return self.judges[self.current].invoke(prompt, **kwargs)
            except QuotaExhausted as e:
                name = self.names[self.current]
                self.current += 1
                if self.current < len(self.judges):
                    self.log(f"{name} reached its limit ({str(e)[:120]}); switching to {self.names[self.current]}")
        raise QuotaExhausted("every model reached its limit")


def build_mapping(
    articles: dict[str, Article],
    index: VectorIndex,
    llm: Any | None = None,
    k: int = K_CANDIDATES,
    min_similarity: float = MIN_SIMILARITY,
    check_band: tuple[float, float] = CHECK_BAND,
    cache: dict[str, str] | None = None,
    on_reply: Any | None = None,
    batch_size: int = 1,
    structured: bool = False,
    on_failure: Any | None = None,
) -> Mapping:
    """Map every Law 14/2025 article (enactment articles excluded) to the old law.

    ``batch_size`` new articles go to the LLM per request (free tiers limit
    requests a day more than tokens). ``cache`` maps a key (new id and candidate
    ids) to an earlier verdict; cached verdicts are reused, and
    ``on_reply(key, text)`` is called for each new one so the caller can save
    progress. Items a batch reply misses are asked again one at a time, and
    ``on_failure(new_ids, reply_text)`` gets every unusable reply. With
    ``structured`` the request carries a strict JSON schema
    (``response_format``), so the model can only answer with valid JSON, known
    article ids, candidate ids and relations.
    """
    cache = {} if cache is None else cache
    floor, confident = check_band
    new_articles = sorted(
        (a for a in articles.values() if a.law == LAW_ID and a.kind == "article"),
        key=lambda a: (is_penalty(a), a.number),  # penalties last: they use the other pairs
    )
    old_penalties = [a for a in articles.values() if a.law == OLD_LAW_ID and a.kind == "article" and is_penalty(a)]
    state = {"stopped": False, "pending": 0, "checks": 0, "unanswered": 0, "structured": structured}

    def candidates(a: Article, penalty: bool) -> list[Candidate]:
        # Enactment articles of the old law are not counterparts: search wider, keep articles only.
        hits = index.search(index.vector(a.id), k + 40, law=OLD_LAW_ID)
        return [
            Candidate(h.id, articles[h.id].number, round(h.score, 4))
            for h in hits
            if h.id in articles and articles[h.id].kind == "article" and is_penalty(articles[h.id]) == penalty
        ][:k]

    def key_of(pair: Pair) -> str:
        return f"{pair.new_id}|" + ",".join(c.id for c in pair.candidates)

    def block(pair: Pair) -> str:
        a = articles[pair.new_id]
        cands = "\n\n".join(f"[{c.id}] {articles[c.id].label_en}:\n{articles[c.id].content}" for c in pair.candidates)
        return f"### Item: new article id {a.id} ({a.label_en})\n{a.content}\n\nCandidates:\n{cands}"

    def judge_all(jobs: list[tuple[Pair, str]]) -> set[str]:
        """Ask the LLM about each (pair, method); return the new ids it answered."""
        state["checks"] += len(jobs)
        pending_before = state["pending"]
        verdicts: dict[str, dict[str, Any]] = {}
        todo = []
        for pair, _ in jobs:
            cached = cache.get(key_of(pair))
            v = parse_judgement(cached, pair.candidates) if cached else None
            if v:
                verdicts[pair.new_id] = {**v, "model": _cached_model(cached)}
            else:
                todo.append(pair)
        def ask(chunk: list[Pair]) -> None:
            if state["stopped"]:
                state["pending"] += len(chunk)
                return
            if len(chunk) == 1:
                a = articles[chunk[0].new_id]
                prompt = JUDGE_PROMPT.format(
                    new_label=a.label_en,
                    new_text=a.content,
                    candidates="\n\n".join(
                        f"[{c.id}] {articles[c.id].label_en}:\n{articles[c.id].content}" for c in chunk[0].candidates
                    ),
                )
            else:
                prompt = BATCH_PROMPT.format(items="\n\n".join(block(p) for p in chunk))
            kwargs = {"response_format": verdict_schema(chunk)} if state["structured"] else {}
            try:
                reply = llm.invoke(prompt, **kwargs)
            except QuotaExhausted:
                state["stopped"] = True
                state["pending"] += len(chunk)
                return
            except Exception as e:  # noqa: BLE001
                if not state["structured"]:
                    raise
                # The endpoint refused the schema: go on without it for the rest of the run.
                state["structured"] = False
                if on_failure is not None:
                    on_failure([p.new_id for p in chunk], f"structured output refused, continuing without it: {e}")
                ask(chunk)
                return
            text = getattr(reply, "content", str(reply))
            if not isinstance(text, str):
                text = json.dumps(text, ensure_ascii=False)
            model = (getattr(reply, "response_metadata", None) or {}).get("model_name")
            raw = {} if len(chunk) == 1 else parse_batch(text)
            failed = []
            for pair in chunk:
                if len(chunk) == 1:
                    v = parse_judgement(text, pair.candidates)
                else:
                    item = raw.get(pair.new_id)
                    v = _validate(item, pair.candidates) if item else None
                if v:  # keep only usable verdicts, so a bad one is asked again
                    v = {**v, "model": model}
                    verdicts[pair.new_id] = v
                    saved = json.dumps({"article": pair.new_id, **v}, ensure_ascii=False)
                    cache[key_of(pair)] = saved
                    if on_reply is not None:
                        on_reply(key_of(pair), saved)
                else:
                    failed.append(pair.new_id)
            if failed and on_failure is not None:
                on_failure(failed, text)

        size = max(1, batch_size)
        for i in range(0, len(todo), size):
            ask(todo[i : i + size])
        if size > 1:  # a batch reply that missed an item: ask about that item alone, once
            for pair in [p for p in todo if p.new_id not in verdicts]:
                if state["stopped"]:
                    break
                ask([pair])
        for pair, method in jobs:
            v = verdicts.get(pair.new_id)
            if v:
                chosen = next((c for c in pair.candidates if c.id == v["match"]), None)
                pair.old_id = chosen.id if chosen else None
                pair.old_number = chosen.number if chosen else None
                pair.similarity = chosen.score if chosen else None
                pair.relation = v["relation"]
                pair.summary_ar = v["summary_ar"]
                pair.summary_en = v["summary_en"]
                pair.confidence = v["confidence"]
                pair.method = method
                pair.llm_model = v.get("model")
        state["unanswered"] += len(jobs) - len(verdicts) - (state["pending"] - pending_before)
        return set(verdicts)

    # Pass 1: the non-penalty articles.
    pairs = [_pair(a, candidates(a, penalty=False)) for a in new_articles if not is_penalty(a)]
    # Confident pairs whose old article went to a better-scoring new article need a check.
    best: dict[str, float] = {}
    for p in pairs:
        if p.candidates:
            best[p.old_id] = max(best.get(p.old_id, 0.0), p.candidates[0].score)
    jobs = []
    for p in pairs:
        if not p.candidates:
            continue
        top = p.candidates[0].score
        if llm is None:
            if top < min_similarity:
                _unpair(p)
        elif floor <= top < confident or (top >= confident and top < best[p.old_id]):
            jobs.append((p, "embedding+llm"))
        elif top < floor:
            _unpair(p)
    if jobs:
        answered = judge_all(jobs)
        for p, _ in jobs:
            if p.new_id not in answered and p.candidates[0].score < min_similarity:
                _unpair(p)  # unchecked (bad reply or quota) and weak: same rule as without an LLM

    # Pass 2: penalty articles, matched through the articles they punish.
    new_to_old = {p.new_number: p.old_number for p in pairs if p.old_number is not None}
    jobs = []
    for a in new_articles:
        if not is_penalty(a):
            continue
        cands = _penalty_candidates(a, old_penalties, new_to_old, index, k)
        by_citation = bool(cands)
        pair = _pair(a, cands or candidates(a, penalty=True))
        if by_citation:
            pair.method = "citations"
        if pair.candidates:
            if llm is not None:
                jobs.append((pair, "citations+llm" if by_citation else "embedding+llm"))
            elif not by_citation:
                _unpair(pair)  # embedding scores between penalty articles say little about what they punish
        pairs.append(pair)
    if jobs:
        answered = judge_all(jobs)
        for p, method in jobs:
            if p.new_id not in answered and method == "embedding+llm":
                _unpair(p)

    pairs.sort(key=lambda p: p.new_number)
    matched = {p.old_id for p in pairs if p.old_id}
    old_left = [a for a in articles.values() if a.law == OLD_LAW_ID and a.kind == "article" and a.id not in matched]
    removed = [a.id for a in sorted(old_left, key=lambda a: a.number)]
    meta = {
        "embedding_model": index.model,
        "candidates_per_article": k,
        "llm_checked": llm is not None,
        "min_similarity": min_similarity,
        "check_band": list(check_band) if llm is not None else None,
        "llm_checks": state["checks"],
        "llm_pending": state["pending"],
        "llm_unanswered": state["unanswered"],
    }
    return Mapping(pairs, removed, meta)


def _cached_model(text: str) -> str | None:
    try:
        d = json.loads(text)
    except json.JSONDecodeError:
        return None
    return d.get("model") if isinstance(d, dict) else None


def _pair(a: Article, cands: list[Candidate]) -> Pair:
    return Pair(
        new_id=a.id,
        new_number=a.number,
        old_id=cands[0].id if cands else None,
        old_number=cands[0].number if cands else None,
        relation="unverified" if cands else "new",
        similarity=cands[0].score if cands else None,
        candidates=cands,
    )


def _unpair(p: Pair) -> None:
    p.old_id = p.old_number = p.similarity = None
    p.relation = "unpaired"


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
