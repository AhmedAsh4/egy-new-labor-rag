"""Scoring for the answer eval (scripts/eval_answers.py); pure functions, tested offline.

For each answer:

* every cited article must exist in the corpus (citation existence);
* each sentence that cites an article is a claim; a judge (the chat model,
  prompted below) says whether the cited article's text supports it
  (citation support);
* on answerable questions: did it cite at least one gold article, and did it
  wrongly refuse?
* on unanswerable questions: did it decline (the abstention gate fired, or no
  grounded answer was given) instead of answering?
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from src.agent.citations import extract_citations

Judge = Callable[[str, str], bool]  # (claim, article text) -> supported?

JUDGE_PROMPT = """You check citations in answers about Egyptian labour law.
Given a CLAIM from an answer and the TEXT of the article it cites, reply with exactly one word:
SUPPORTED if the article text states or directly implies the claim (numbers, durations and conditions must match),
NOT_SUPPORTED otherwise (the claim adds facts, contradicts the text, or the article is about something else)."""

_SENTENCE = re.compile(r"(?<=[.!?؟\n])\s+")


def claims(answer: str) -> list[tuple[str, list[str]]]:
    """Sentences that cite something, with the ids they cite."""
    out = []
    for s in _SENTENCE.split(answer):
        ids = extract_citations(s)
        if ids:
            out.append((s.strip(), ids))
    return out


def parse_verdict(text: str) -> bool:
    t = text.strip().upper()
    return t.startswith("SUPPORTED") or ("SUPPORTED" in t and "NOT_SUPPORTED" not in t and "NOT SUPPORTED" not in t)


@dataclass
class CitationCheck:
    claim: str
    article: str
    exists: bool
    supported: bool | None  # None when the article does not exist


@dataclass
class AnswerScore:
    id: str
    answerable: bool
    grounded: bool
    abstained: bool
    citations: list[str]
    checks: list[CitationCheck] = field(default_factory=list)
    gold_hit: bool | None = None

    @property
    def declined(self) -> bool:
        """No grounded answer: the gate abstained or the agent fell back."""
        return self.abstained or not self.grounded


def score_answer(qid: str, answer: str, grounded: bool, abstained: bool, article_text: Callable[[str], str | None], judge: Judge, gold: list[str] | None) -> AnswerScore:
    cited = extract_citations(answer) if grounded else []
    s = AnswerScore(qid, gold is not None, grounded, abstained, cited)
    for claim, ids in claims(answer) if grounded else []:
        for i in ids:
            text = article_text(i)
            s.checks.append(CitationCheck(claim, i, text is not None, None if text is None else judge(claim, text)))
    if gold is not None:
        s.gold_hit = any(c in gold for c in cited)
    return s


def summarize(scores: list[AnswerScore]) -> dict:
    ans = [s for s in scores if s.answerable]
    una = [s for s in scores if not s.answerable]
    checks = [c for s in scores for c in s.checks]
    existing = [c for c in checks if c.exists]

    def rate(xs: list, pred) -> float | None:
        return sum(1 for x in xs if pred(x)) / len(xs) if xs else None

    return {
        "answerable": len(ans),
        "unanswerable": len(una),
        "citations_checked": len(checks),
        "citation_exists": rate(checks, lambda c: c.exists),
        "citation_supported": rate(existing, lambda c: c.supported),
        "answers_fully_supported": rate([s for s in ans if s.checks], lambda s: all(c.supported for c in s.checks)),
        "answerable_grounded": rate(ans, lambda s: s.grounded),
        "answerable_gold_cited": rate(ans, lambda s: bool(s.gold_hit)),
        "false_refusals": rate(ans, lambda s: s.declined),
        "unanswerable_declined": rate(una, lambda s: s.declined),
        "unanswerable_gate_abstained": rate(una, lambda s: s.abstained),
    }


def llm_judge(model) -> Judge:
    """A judge backed by a LangChain chat model (temperature 0)."""

    def judge(claim: str, text: str) -> bool:
        reply = model.invoke([("system", JUDGE_PROMPT), ("human", f"CLAIM:\n{claim}\n\nTEXT:\n{text[:4000]}")])
        return parse_verdict(reply.content if isinstance(reply.content, str) else str(reply.content))

    return judge
