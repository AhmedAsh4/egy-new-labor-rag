import json
from pathlib import Path

import pytest

from scripts.eval_retrieval import QUESTIONS, score

ROOT = Path(__file__).resolve().parent.parent


def test_metrics():
    s = score(["9", "124", "5"], ["124", "125"])
    assert s["recall@5"] == 0.5 and s["recall@10"] == 0.5 and s["mrr"] == 0.5
    assert score(["1"] * 10 + ["124"], ["124"]) == {"recall@5": 0.0, "recall@10": 0.0, "mrr": 0.0}


def test_eval_set_is_well_formed():
    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    ids = {a["id"] for a in json.loads((ROOT / "data/files/chunks.json").read_text(encoding="utf-8"))}
    qs = data["questions"]
    assert 40 <= len(qs) <= 60 and 5 <= len(data["unanswerable"]) <= 10
    assert len({q["id"] for q in qs + data["unanswerable"]}) == len(qs) + len(data["unanswerable"])
    assert {q["lang"] for q in qs} == {"ar", "ar-eg", "en"}
    for q in qs:
        assert q["gold"] and all(g in ids for g in q["gold"]), q
    assert all(u["search_query"] for u in data["unanswerable"])
    assert "DRAFT" in data["status"]


def test_committed_results_match_the_bm25_run():
    from scripts.build_index import existing, load_all
    from scripts.eval_retrieval import System, _bm25, evaluate
    from src.lexical import LexicalIndex
    from src.rag import DEFAULT_CHUNKS

    committed = json.loads((ROOT / "eval/results/retrieval.json").read_text(encoding="utf-8"))["systems"]["bm25"]["overall"]
    lexical = LexicalIndex(load_all(existing([ROOT / c for c in DEFAULT_CHUNKS])))
    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    now = evaluate(System("bm25", _bm25(lexical)), data["questions"])["overall"]
    assert now == pytest.approx(committed), "rerun python -m scripts.eval_retrieval"
