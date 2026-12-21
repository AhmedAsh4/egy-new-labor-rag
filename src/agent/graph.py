"""The answering agent: a small LangGraph workflow.

    agent ──tool calls──▶ tools ──▶ agent ...
      │ (no tool calls)
      ▼
    check citations ──ok──▶ END
      │ missing / not backed by a tool result
      ▼
    one retry with a correction, then a fallback answer

An answer is accepted only if it cites at least one article and every article
it cites was returned by a tool in this conversation (search results,
calculator articles or the comparison). Tool rounds and retries are bounded.

Abstention: when search_law finds no article that matches closely enough
(src/abstain.py) it returns no evidence. If the model then answers with no
evidence at all, the graph replies with a fixed "the law doesn't seem to cover
this" message instead of retrying, and marks the answer as abstained.
"""

from __future__ import annotations

import json
import operator
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from src.agent.citations import extract_citations

MAX_TOOL_ROUNDS = 4
MAX_CITATION_RETRIES = 1
RECURSION_LIMIT = 25

SYSTEM_PROMPT = """You are a careful assistant for Egyptian labour law. The law in force is Labour Law No. 14 of 2025; Law No. 12 of 2003 is the old law.

Rules:
1. Always use the tools. Search the law (search_law) before answering. For amounts, use the calculator tools; never work out legal figures yourself.
2. Answer only from what the tools returned. If they do not cover the question, say so.
3. Cite after every claim, in exactly these forms:
   - Law 14/2025: [Article 124] in English, [مادة ١٢٤] in Arabic
   - its enactment articles: [Enactment article 4] / [مادة إصدار ٤]
   - Law 12/2003: [Article 47 of Law 12/2003] / [مادة ٤٧ من قانون ١٢ لسنة ٢٠٠٣]
   Cite one article per bracket, and only articles that a tool returned.
4. Calculator results list open_questions. For kind "assumption", say plainly that the figure rests on that assumption (the law is silent). When is_minimum is true, say the amount is a minimum.
5. Answer in the language of the user's question (Egyptian Arabic is fine). Be short and practical.
6. If search_law returns "abstained" or nothing relevant, try other formal Arabic terms once; if the law still does not cover the question, say so plainly instead of guessing.
7. This is a portfolio demo giving general legal information, not legal advice; for a real case suggest a lawyer or the labour office."""

CORRECTION = (
    "Your answer must cite the articles it relies on, in the exact bracket forms from the rules, "
    "and only articles that the tools returned. Articles returned so far: {evidence}. "
    "If none fit, call search_law first. Rewrite the answer."
)

ABSTAIN = {
    "ar": "مش لاقي في نص قانون العمل ١٤ لسنة ٢٠٢٥ مادة بتجاوب على السؤال ده، فالأغلب إنه خارج نطاق القانون (زي الضرايب أو التأمينات أو قوانين تانية). لو تقدر تعيد صياغته بكلمات تانية جرّب، أو اسأل محامي أو مكتب العمل.",
    "en": "I can't find an article of Labour Law 14/2025 that answers this, so it is probably outside this law (for example tax, social insurance or other laws). Try rephrasing, or ask a lawyer or the labour office.",
}

FALLBACK = {
    "ar": "معرفتش أوصل لإجابة مستندة لمواد القانون. جرّب تعيد صياغة السؤال، أو راجع المواد دى: {arts}",
    "en": "I couldn't produce an answer backed by the law's articles. Try rephrasing, or see these articles: {arts}",
}


def is_arabic(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum("\u0600" <= c <= "\u06ff" for c in letters) / len(letters) > 0.5


def _union(a: list[str], b: list[str]) -> list[str]:
    return a + [x for x in b if x not in a]


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    evidence: Annotated[list[str], _union]
    tool_rounds: Annotated[int, operator.add]
    retries: Annotated[int, operator.add]
    abstained_searches: Annotated[int, operator.add]
    grounded: bool


@dataclass
class AgentAnswer:
    answer: str
    citations: list[str]
    grounded: bool
    tools_used: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    abstained: bool = False


def _evidence_from(messages: list[AnyMessage]) -> list[str]:
    ids: list[str] = []
    for m in messages:
        if isinstance(m, ToolMessage):
            try:
                ids = _union(ids, [str(i) for i in json.loads(m.content).get("article_ids", [])])
            except (ValueError, AttributeError, TypeError):
                continue
    return ids


def _abstentions(messages: list[AnyMessage]) -> int:
    n = 0
    for m in messages:
        if isinstance(m, ToolMessage):
            try:
                n += bool(json.loads(m.content).get("abstained"))
            except (ValueError, AttributeError, TypeError):
                continue
    return n


def build_graph(model: Any, tools: list) -> Any:
    """Compile the agent graph around a chat model that supports tool calling."""
    model_with_tools = model.bind_tools(tools)
    tool_node = ToolNode(tools)

    def agent(state: AgentState) -> dict:
        reply = model_with_tools.invoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]])
        return {"messages": [reply], "tool_rounds": 1 if getattr(reply, "tool_calls", None) else 0}

    def tools_step(state: AgentState) -> dict:
        out = tool_node.invoke(state)
        return {"messages": out["messages"], "evidence": _evidence_from(out["messages"]), "abstained_searches": _abstentions(out["messages"])}

    def check(state: AgentState) -> dict:
        last = state["messages"][-1]
        cited = extract_citations(last.content if isinstance(last.content, str) else str(last.content))
        ok = bool(cited) and all(c in state["evidence"] for c in cited)
        if ok:
            return {"grounded": True}
        if state["retries"] < MAX_CITATION_RETRIES:
            note = CORRECTION.format(evidence=", ".join(state["evidence"]) or "none")
            return {"messages": [HumanMessage(note)], "retries": 1, "grounded": False}
        return {"grounded": False}

    def fallback(state: AgentState) -> dict:
        question = next((m.content for m in state["messages"] if isinstance(m, HumanMessage)), "")
        lang = "ar" if is_arabic(str(question)) else "en"
        arts = ", ".join(state["evidence"][:5]) or "-"
        return {"messages": [AIMessage(FALLBACK[lang].format(arts=arts))], "grounded": False}

    def abstain(state: AgentState) -> dict:
        question = next((m.content for m in state["messages"] if isinstance(m, HumanMessage)), "")
        lang = "ar" if is_arabic(str(question)) else "en"
        return {"messages": [AIMessage(ABSTAIN[lang])], "grounded": False}

    def after_agent(state: AgentState) -> str:
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools" if state["tool_rounds"] <= MAX_TOOL_ROUNDS else "fallback"
        if not state["evidence"] and state.get("abstained_searches", 0) > 0:
            return "abstain"
        return "check"

    def after_check(state: AgentState) -> str:
        if state.get("grounded"):
            return END
        return "agent" if isinstance(state["messages"][-1], HumanMessage) else "fallback"

    g = StateGraph(AgentState)
    g.add_node("agent", agent)
    g.add_node("tools", tools_step)
    g.add_node("check", check)
    g.add_node("fallback", fallback)
    g.add_node("abstain", abstain)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", after_agent, ["tools", "check", "fallback", "abstain"])
    g.add_edge("abstain", END)
    g.add_edge("tools", "agent")
    g.add_conditional_edges("check", after_check, ["agent", "fallback", END])
    g.add_edge("fallback", END)
    return g.compile()


def run_agent(graph: Any, query: str, history: list[dict[str, str]] | None = None) -> AgentAnswer:
    """Answer one question. ``history`` holds earlier user/assistant turns (bounded by the API)."""
    messages: list[AnyMessage] = []
    for turn in history or []:
        cls = HumanMessage if turn["role"] == "user" else AIMessage
        messages.append(cls(turn["content"]))
    messages.append(HumanMessage(query))
    state = graph.invoke(
        {"messages": messages, "evidence": [], "tool_rounds": 0, "retries": 0, "abstained_searches": 0, "grounded": False},
        {"recursion_limit": RECURSION_LIMIT},
    )
    final = state["messages"][-1]
    answer = final.content if isinstance(final.content, str) else str(final.content)
    tools_used = [c["name"] for m in state["messages"] if isinstance(m, AIMessage) for c in (m.tool_calls or [])]
    return AgentAnswer(
        answer=answer,
        citations=extract_citations(answer) if state.get("grounded") else [],
        grounded=bool(state.get("grounded")),
        tools_used=tools_used,
        evidence=state["evidence"],
        abstained=answer in ABSTAIN.values(),
    )
