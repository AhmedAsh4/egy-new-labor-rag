import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.answer_eval import claims, llm_judge, parse_verdict, score_answer, summarize

ROOT = Path(__file__).resolve().parent.parent
TEXTS = {"124": "يستحق العامل إجازة سنوية مدتها خمسة عشر يومًا في السنة الأولى", "165": "تعويض لا يقل عن أجر شهرين عن كل سنة"}


def text(i):
    return TEXTS.get(i)


def judge_by_keyword(claim, article):
    return ("15" in claim and "خمسة عشر" in article) or ("two months" in claim and "شهرين" in article)


def test_claims_split_by_sentence():
    a = "Leave is 15 days [Article 124]. Dismissal pays at least two months per year [Article 165]. Ask a lawyer."
    assert claims(a) == [("Leave is 15 days [Article 124].", ["124"]), ("Dismissal pays at least two months per year [Article 165].", ["165"])]


def test_verdict_parsing():
    assert parse_verdict("SUPPORTED") and parse_verdict(" supported.")
    assert not parse_verdict("NOT_SUPPORTED") and not parse_verdict("NOT SUPPORTED: wrong number")


def test_scores_existence_support_and_gold():
    a = "Leave is 15 days [Article 124]. It is 30 days after 5 years [Article 124]. See also [Article 999]."
    s = score_answer("q1", a, True, False, text, judge_by_keyword, gold=["124"])
    assert [(c.article, c.exists, c.supported) for c in s.checks] == [("124", True, True), ("124", True, False), ("999", False, None)]
    assert s.gold_hit and not s.declined


def test_unanswerable_declined_and_summary():
    good = score_answer("q1", "Leave is 15 days [Article 124].", True, False, text, judge_by_keyword, gold=["124"])
    wrong = score_answer("q2", "Fallback text", False, False, text, judge_by_keyword, gold=["165"])
    gate = score_answer("u1", "outside the law", False, True, text, judge_by_keyword, gold=None)
    answered = score_answer("u2", "Tax is 10% [Article 165].", True, False, text, judge_by_keyword, gold=None)
    s = summarize([good, wrong, gate, answered])
    assert s["answerable"] == 2 and s["unanswerable"] == 2
    assert s["citation_exists"] == 1.0 and s["citation_supported"] == 0.5
    assert s["false_refusals"] == 0.5 and s["answerable_gold_cited"] == 0.5
    assert s["unanswerable_declined"] == 0.5 and s["unanswerable_gate_abstained"] == 0.5


def test_llm_judge_uses_the_model_reply():
    model = SimpleNamespace(invoke=lambda msgs: SimpleNamespace(content="NOT_SUPPORTED"))
    assert llm_judge(model)("claim", "text") is False


def test_end_to_end_with_scripted_agent(rag):
    pytest.importorskip("langgraph")
    from src.agent import build_graph, make_tools, run_agent
    from tests.fake_llm import ScriptedChatModel, tool_call

    model = ScriptedChatModel(responses=[tool_call("search_law", {"query": "مدة الإجازة السنوية"}), "Leave is 15 days in year one [Article 124]."], seen=[])
    out = run_agent(build_graph(model, make_tools(rag)), "leave?")
    s = score_answer("q", out.answer, out.grounded, out.abstained, lambda i: rag.get(i).content if rag.get(i) else None, lambda c, t: "15" in c, ["124"])
    assert s.gold_hit and s.checks and all(c.exists and c.supported for c in s.checks)


def test_script_skips_cleanly_without_a_key(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("LLM_API_KEY", "GROQ_API_KEY")}
    r = subprocess.run([sys.executable, "-m", "scripts.eval_answers", "--out", str(tmp_path)], cwd=ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "Skipped" in r.stdout and not list(tmp_path.iterdir())
