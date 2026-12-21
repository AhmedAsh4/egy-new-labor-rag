"""One retrieval, one LLM call: the answer path for the serverless API.

The Docker stack runs a LangGraph agent that may search several times and call calculators.
On the free tier every LLM call spends a quota of a few hundred a day and each request has 45
seconds, so the function does one search and at most one call:

1. retrieve the top articles (src/cloud/search.py);
2. if the abstention gate fires (src/abstain.py), answer "the law doesn't cover this" with no
   LLM call at all;
3. otherwise send the articles, each with the exact citation to use, and keep only citations of
   articles that were sent (the same check the agent does).

The calculators stay in the browser (frontend/src/lib/calc.ts), where they cost nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.agent.citations import extract_citations
from src.corpus import OLD_LAW_ID, Article, to_arabic_digits
from src.cloud import llm

TOP_K = 5
MAX_ARTICLE_CHARS = 2500  # a few articles run past 6,000 characters; their start carries the rule

SYSTEM_PROMPT = """You are a careful assistant for Egyptian labour law. The law in force is Labour Law No. 14 of 2025; Law No. 12 of 2003 is the old law.

Rules:
1. Answer only from the articles given below. If they do not cover the question, say so plainly instead of guessing.
2. Cite after every claim using the exact citation shown with each article, one article per bracket, and only articles given below.
3. Answer in the language of the user's question (Egyptian Arabic is fine). Be short and practical.
4. Do not compute legal amounts yourself; point to the site's calculators instead.
5. This is a portfolio demo giving general legal information, not legal advice; for a real case suggest a lawyer or the labour office."""

ABSTAIN = {
    "ar": "مش لاقي في نص قانون العمل ١٤ لسنة ٢٠٢٥ مادة بتجاوب على السؤال ده، فالأغلب إنه خارج نطاق القانون (زي الضرايب أو التأمينات أو قوانين تانية). لو تقدر تعيد صياغته بكلمات تانية جرّب، أو اسأل محامي أو مكتب العمل.",
    "en": "I can't find an article of Labour Law 14/2025 that answers this, so it is probably outside this law (for example tax, social insurance or other laws). Try rephrasing, or ask a lawyer or the labour office.",
}

BUSY = {
    "ar": "الديمو عليه ضغط دلوقتي (الحد المجاني للنموذج خلص مؤقتًا). جرّب كمان شوية، والبحث في المواد لسه شغال.",
    "en": "The demo is busy right now (the free model quota is used up for the moment). Try again in a little while; article search still works.",
}


def is_arabic(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum("\u0600" <= c <= "\u06ff" for c in letters) / len(letters) > 0.5


def citation(a: Article, arabic: bool) -> str | None:
    """The bracket form src/agent/citations.py recognises, or None (old-law enactment articles)."""
    if a.law == OLD_LAW_ID:
        if a.kind != "article":
            return None
        return f"[مادة {to_arabic_digits(a.number)} من قانون ١٢ لسنة ٢٠٠٣]" if arabic else f"[Article {a.number} of Law 12/2003]"
    if a.kind == "issuance":
        return f"[مادة إصدار {to_arabic_digits(a.number)}]" if arabic else f"[Enactment article {a.number}]"
    return f"[مادة {to_arabic_digits(a.number)}]" if arabic else f"[Article {a.number}]"


def context_block(articles: list[Article], arabic: bool) -> str:
    parts = []
    for a in articles:
        body = a.content if len(a.content) <= MAX_ARTICLE_CHARS else a.content[:MAX_ARTICLE_CHARS] + " …"
        cite = citation(a, arabic) or a.label_en
        head = " - ".join([a.label_ar, *a.sections])
        parts.append(f"### {a.label_en} (law {a.law}). Cite as: {cite}\n{head}\n{body}")
    return "\n\n".join(parts)


@dataclass
class Answer:
    answer: str
    citations: list[str]
    grounded: bool
    abstained: bool = False
    busy: bool = False
    provider: str | None = None
    evidence: list[str] = field(default_factory=list)


def answer(question: str, history: list[dict], articles: list[Article], abstain: bool, chain=None, transport=llm.urllib_transport) -> Answer:
    arabic = is_arabic(question)
    lang = "ar" if arabic else "en"
    evidence = [a.id for a in articles]
    if abstain or not articles:
        return Answer(ABSTAIN[lang], [], False, abstained=True, evidence=evidence)
    messages = [{"role": "system", "content": SYSTEM_PROMPT + "\n\nArticles:\n\n" + context_block(articles, arabic)}]
    messages += [{"role": t["role"], "content": t["content"]} for t in history]
    messages.append({"role": "user", "content": question})
    try:
        reply = llm.complete(messages, chain=chain, transport=transport)
    except llm.LLMBusy:
        return Answer(BUSY[lang], [], False, busy=True, evidence=evidence)
    cited = [i for i in extract_citations(reply.text) if i in evidence]
    return Answer(reply.text, cited, bool(cited), provider=reply.provider, evidence=evidence)
