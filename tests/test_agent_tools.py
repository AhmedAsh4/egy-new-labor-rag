import json

import pytest

pytest.importorskip("langchain_core")

from src.agent.tools import make_tools  # noqa: E402
from src.mapping import Candidate, Mapping, Pair  # noqa: E402


def tools_by_name(rag, mapping=None):
    return {t.name: t for t in make_tools(rag, mapping)}


def test_search_law_returns_articles_and_ids(rag):
    t = tools_by_name(rag)["search_law"]
    out = json.loads(t.invoke({"query": rag.articles["124"].content, "k": 3}))
    assert out["article_ids"][0] == "124"
    assert out["results"][0]["label_en"] and out["results"][0]["law"] == "14/2025"


def test_search_old_law_before_it_is_loaded(rag):
    out = json.loads(tools_by_name(rag)["search_law"].invoke({"query": "x", "law": "12/2003"}))
    assert out["article_ids"] == [] and "not loaded" in out["error"]


def test_calculator_payload(rag):
    t = tools_by_name(rag)["end_of_service_pay"]
    out = json.loads(t.invoke({"monthly_wage": 6000, "service_years": 4, "case": "unlawful_dismissal"}))
    assert out["is_minimum"] is True
    assert "165" in out["article_ids"]
    assert out["amount_egp"] and out["steps"]


def test_calculator_error_is_reported_not_raised(rag):
    t = tools_by_name(rag)["end_of_service_pay"]
    out = json.loads(t.invoke({"monthly_wage": -1, "service_years": 4, "case": "economic"}))
    assert out["article_ids"] == [] and out["error"]


def test_leave_and_overtime_tools(rag):
    tools = tools_by_name(rag)
    leave = json.loads(tools["annual_leave_days"].invoke({"service_years": 3, "age": 30}))
    assert "124" in leave["article_ids"]
    ot = json.loads(tools["overtime_pay"].invoke({"hourly_wage": 50, "day_hours": 2}))
    assert "121" in ot["article_ids"]
    notice = json.loads(tools["notice_pay"].invoke({"monthly_wage": 6000, "ended_by": "employer"}))
    assert {"156", "164"} & set(notice["article_ids"])


def test_compare_without_mapping(rag):
    out = json.loads(tools_by_name(rag)["compare_old_new"].invoke({"new_article": 124}))
    assert out["article_ids"] == [] and "not been built" in out["error"]


def test_compare_with_mapping_new_article(rag):
    mapping = Mapping([Pair("12", 12, None, None, "new", None, [])], [])
    out = json.loads(tools_by_name(rag, mapping)["compare_old_new"].invoke({"new_article": 12}))
    assert out["relation"] == "new" and out["old"] is None and out["article_ids"] == ["12"]
    assert out["verified"] is False
    out = json.loads(tools_by_name(rag, mapping)["compare_old_new"].invoke({"new_article": 13}))
    assert "No mapping" in out["error"]


def test_tools_work_without_any_keys(tmp_path):
    from src.rag import LaborRAG
    from tests.conftest import CHUNKS

    rag = LaborRAG(CHUNKS, tmp_path / "none.npz")  # keyword search, no embedder
    tools = tools_by_name(rag)
    out = json.loads(tools["search_law"].invoke({"query": "ساعات العمل الإضافية الليلية", "k": 3}))
    assert out["article_ids"][0] == "121"
    ot = json.loads(tools["overtime_pay"].invoke({"monthly_wage": 9600, "day_hours": 10}))
    assert ot["amount_egp"] == "540.00"
    assert any(q["id"] == "hourly-wage" and q["kind"] == "assumption" for q in ot["open_questions"])
