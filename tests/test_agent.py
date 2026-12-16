import json

import pytest

pytest.importorskip("langgraph")

from langchain_core.messages import HumanMessage, ToolMessage  # noqa: E402

from src.agent import build_graph, make_tools, related_questions, run_agent  # noqa: E402
from src.agent.graph import MAX_TOOL_ROUNDS  # noqa: E402
from tests.fake_llm import ScriptedChatModel, tool_call  # noqa: E402


def agent_with(rag, responses):
    model = ScriptedChatModel(responses=responses, seen=[])
    return model, build_graph(model, make_tools(rag))


def search(rag, article="124"):
    return tool_call("search_law", {"query": rag.articles[article].content, "k": 3})


def test_tool_call_then_cited_answer(rag):
    model, graph = agent_with(rag, [search(rag), "Annual leave is 15 days in the first year [Article 124]."])
    out = run_agent(graph, "How many leave days do I get?")
    assert out.grounded
    assert out.citations == ["124"]
    assert out.tools_used == ["search_law"]
    assert "124" in out.evidence
    # the tool result reached the model on its second turn
    assert any(isinstance(m, ToolMessage) and "124" in json.loads(m.content)["article_ids"] for m in model.seen[1])


def test_calculator_articles_count_as_evidence(rag):
    calc = tool_call("end_of_service_pay", {"monthly_wage": 6000, "service_years": 4, "case": "unlawful_dismissal"})
    _, graph = agent_with(rag, [calc, "At least 48,000 EGP [Article 165]."])
    out = run_agent(graph, "I was fired unfairly after 4 years on 6000 a month")
    assert out.grounded and out.citations == ["165"]


def test_uncited_answer_gets_one_retry(rag):
    model, graph = agent_with(rag, [search(rag), "15 days.", "15 days [Article 124]."])
    out = run_agent(graph, "leave?")
    assert out.grounded and out.citations == ["124"]
    correction = model.seen[2][-1]
    assert isinstance(correction, HumanMessage) and "124" in correction.content


def test_uncited_twice_falls_back_in_english(rag):
    _, graph = agent_with(rag, [search(rag), "15 days.", "Still 15 days."])
    out = run_agent(graph, "How much leave do I get?")
    assert not out.grounded and out.citations == []
    assert out.answer.startswith("I couldn't produce an answer") and "124" in out.answer


def test_fallback_is_arabic_for_arabic_questions(rag):
    _, graph = agent_with(rag, ["١٥ يوم", "١٥ يوم برضه"])
    out = run_agent(graph, "الإجازة السنوية كام يوم؟")
    assert not out.grounded
    assert out.answer.startswith("معرفتش")


def test_citing_an_article_no_tool_returned_is_rejected(rag):
    _, graph = agent_with(rag, [search(rag), "See [Article 124] and [Article 250].", "Only [Article 250]."])
    out = run_agent(graph, "leave?")
    assert not out.grounded


def test_answer_without_tools_is_rejected(rag):
    _, graph = agent_with(rag, ["Leave is 15 days [Article 124].", "Leave is 15 days [Article 124]."])
    assert not run_agent(graph, "leave?").grounded


def test_tool_rounds_are_bounded(rag):
    calls = [tool_call("search_law", {"query": f"q{i}"}, call_id=f"c{i}") for i in range(MAX_TOOL_ROUNDS + 1)]
    model, graph = agent_with(rag, calls)
    out = run_agent(graph, "loop forever")
    assert not out.grounded
    assert len(model.seen) == MAX_TOOL_ROUNDS + 1  # the extra call is not executed


def test_history_is_passed_to_the_model(rag):
    model, graph = agent_with(rag, [search(rag), "Yes [Article 124]."])
    run_agent(graph, "and after 10 years?", [{"role": "user", "content": "leave?"}, {"role": "assistant", "content": "15 days"}])
    first = model.seen[0]
    assert [type(m).__name__ for m in first[1:]] == ["HumanMessage", "AIMessage", "HumanMessage"]


def test_related_questions():
    model = ScriptedChatModel(responses=["1. What about sick leave?\n2) Can leave be carried over?\n- Is leave paid?\nok"], seen=[])
    assert related_questions(model, "leave?", "15 days") == ["What about sick leave?", "Can leave be carried over?", "Is leave paid?"]
    broken = ScriptedChatModel(responses=[RuntimeError("down")], seen=[])
    assert related_questions(broken, "leave?", "x") == []


def test_model_errors_propagate(rag):
    _, graph = agent_with(rag, [RuntimeError("rate limited")])
    with pytest.raises(RuntimeError):
        run_agent(graph, "leave?")


