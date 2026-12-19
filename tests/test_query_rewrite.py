import json
from pathlib import Path

from types import SimpleNamespace

from scripts.build_search_index import NORMALIZE_CASES, normalize_cases
from src.query_rewrite import QueryRewriter, needs_rewrite, rewriter_from_env
from src.rag import LaborRAG

ROOT = Path(__file__).resolve().parent.parent
CHUNKS = ROOT / "data/files/chunks.json"


class Model:
    def __init__(self, reply="الإجازة السنوية", fail=False):
        self.reply, self.fail, self.calls = reply, fail, 0

    def invoke(self, messages):
        self.calls += 1
        if self.fail:
            raise TimeoutError("slow")
        return SimpleNamespace(content=self.reply)


def test_detects_dialect_and_english_only():
    assert needs_rewrite("ازاي آخد إجازتي؟")
    assert needs_rewrite("how much annual leave do I get?")
    assert not needs_rewrite("الإجازة السنوية للعامل")
    assert not needs_rewrite("124")


def test_rewrites_cleans_and_caches():
    m = Model('"الإجازة السنوية"\nextra line')
    r = QueryRewriter(m)
    assert r("annual leave?") == "الإجازة السنوية"
    assert r("annual leave?") == "الإجازة السنوية"
    assert m.calls == 1
    assert r("الإجازة السنوية للعامل") == "الإجازة السنوية للعامل" and m.calls == 1  # formal: not sent


def test_falls_back_to_the_raw_query():
    assert QueryRewriter(Model(fail=True))("annual leave") == "annual leave"
    assert QueryRewriter(Model(reply=""))("annual leave") == "annual leave"
    assert QueryRewriter(Model(reply="annual vacation"))("annual leave") == "annual leave"  # no Arabic


def test_rewrite_helps_keyword_search():
    plain = LaborRAG(CHUNKS, backend="lexical")
    rewritten = LaborRAG(CHUNKS, backend="lexical", rewriter=QueryRewriter(Model("عدد أيام الإجازة السنوية")))
    q = "how many days of annual leave do I get?"
    assert plain.retrieve(q) == []
    assert "124" in [h.article.id for h in rewritten.retrieve(q)]


def test_flag_off_or_no_key_means_no_rewriter(monkeypatch):
    monkeypatch.delenv("QUERY_REWRITE", raising=False)
    assert rewriter_from_env() is None
    monkeypatch.setenv("QUERY_REWRITE", "1")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert rewriter_from_env() is None


def test_normalisation_fixtures_are_current():
    """tests/data/normalize_cases.json: python -m scripts.build_search_index. search.test.ts replays it."""
    assert json.loads(NORMALIZE_CASES.read_text(encoding="utf-8")) == normalize_cases()
