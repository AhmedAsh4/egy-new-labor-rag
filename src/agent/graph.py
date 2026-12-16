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
4. When a calculator reports open_questions, tell the user which parts are not settled by the law. When is_minimum is true, say the amount is a minimum.
5. Answer in the language of the user's question (Egyptian Arabic is fine). Be short and practical.
6. This is legal information, not legal advice; suggest a lawyer or the labour office for disputes."""

CORRECTION = (
    "Your answer must cite the articles it relies on, in the exact bracket forms from the rules, "
    "and only articles that the tools returned. Articles returned so far: {evidence}. "
    "If none fit, call search_law first. Rewrite the answer."
)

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
    grounded: bool


@dataclass
class AgentAnswer:
    answer: str
    citations: list[str]
    grounded: bool
    tools_used: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)


def _evidence_from(messages: list[AnyMessage]) -> list[str]:
    ids: list[str] = []
    for m in messages:
        if isinstance(m, ToolMessage):
            try:
                ids = _union(ids, [str(i) for i in json.loads(m.content).get("article_ids", [])])
            except (ValueError, AttributeError, TypeError):
                continue
    return ids


def build_graph(model: Any, tools: list) -> Any:
    """Compile the agent graph around a chat model that supports tool calling."""
    model_with_tools = model.bind_tools(tools)
    tool_node = ToolNode(tools)

    def agent(state: AgentState) -> dict:
        reply = model_with_tools.invoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]])
        return {"messages": [reply], "tool_rounds": 1 if getattr(reply, "tool_calls", None) else 0}

    def tools_step(state: AgentState) -> dict:
        out = tool_node.invoke(state)
        return {"messages": out["messages"], "evidence": _evidence_from(out["messages"])}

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

    def after_agent(state: AgentState) -> str:
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools" if state["tool_rounds"] <= MAX_TOOL_ROUNDS else "fallback"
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
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", after_agent, ["tools", "check", "fallback"])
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
        {"messages": messages, "evidence": [], "tool_rounds": 0, "retries": 0, "grounded": False},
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
    )


RELATED_PROMPT = """Suggest exactly 3 short follow-up questions (under 15 words each) a worker might ask next about Egyptian labour law, in {language}, one per line, no numbering.

Question: {question}
Answer: {answer}"""


def related_questions(model: Any, question: str, answer: str) -> list[str]:
    """Three follow-up questions for the UI chips; [] if the call fails."""
    language = "Arabic" if is_arabic(question) else "English"
    try:
        reply = model.invoke(RELATED_PROMPT.format(language=language, question=question, answer=answer[:600]))
    except Exception:
        return []
    lines = [line.strip().lstrip("0123456789.-) •") for line in str(reply.content).splitlines()]
    return [line for line in lines if len(line) > 5][:3]
