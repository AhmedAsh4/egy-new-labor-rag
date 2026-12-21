import json
from pathlib import Path

import numpy as np
import pytest

from scripts.build_index import existing
from scripts.build_search_index import HYBRID_CASES, hybrid_cases
from src.hybrid import DenseIndex, fuse, hybrid_search, quantize, rrf
from src.lexical import LexicalIndex
from src.rag import DEFAULT_CHUNKS
from scripts.build_index import load_all

ROOT = Path(__file__).resolve().parent.parent
PATHS = existing([ROOT / c for c in DEFAULT_CHUNKS])


def test_rrf_scores_and_order():
    fused = rrf([["a", "b", "c"], ["c", "d", "a"]])
    assert [i for i, _ in fused] == ["a", "c", "b", "d"]  # a and c tie; a was seen first
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 63)
    assert rrf([["a"], ["b"]], order={"b": 0, "a": 1})[0][0] == "b"
    assert rrf([[], []]) == []


def test_one_sided_documents_still_count():
    fused = dict(fuse(["x"], ["y", "x"], k=5))
    assert fused["x"] > fused["y"] > 0


def test_quantize_round_trips_through_json():
    rng = np.random.default_rng(0)
    idx = DenseIndex(["1", "2", "3"], ["14/2025"] * 3, quantize(rng.standard_normal((3, 8))), {"model": "t"})
    again = DenseIndex.from_dict(json.loads(json.dumps(idx.to_dict())))
    assert np.array_equal(again.vectors, idx.vectors) and again.meta["model"] == "t"
    assert (np.abs(idx.vectors).max(axis=1) == 127).all()
    q = idx.vectors[1].astype(float)
    assert idx.search(q, 1)[0].id == "2"
    assert idx.search(q, 3, law="12/2003") == []


def test_dense_search_rejects_wrong_dimensions():
    idx = DenseIndex(["1"], ["14/2025"], quantize(np.ones((1, 4))), {})
    with pytest.raises(ValueError):
        idx.search([1.0, 0.0], 1)


def test_hybrid_falls_back_to_bm25_without_vectors():
    lexical = LexicalIndex(load_all(PATHS))
    q = "الإجازة السنوية"
    assert hybrid_search(lexical, None, q, None, 3) == [(h.id, h.score) for h in lexical.search(q, 3)]


def test_fixtures_are_current():
    """tests/data/hybrid_cases.json: python -m scripts.build_search_index. The frontend replays it."""
    assert json.loads(HYBRID_CASES.read_text(encoding="utf-8")) == json.loads(json.dumps(hybrid_cases(PATHS), ensure_ascii=False))


def test_abstention_threshold_tuning_keeps_answerable_first():
    from src.abstain import tune_threshold

    t = tune_threshold([0.9, 0.8, 0.6, 0.5], [0.1, 0.55, 0.95], min_kept=0.75)
    assert t["threshold"] == 0.6 and t["answerable_kept"] == 0.75
    assert t["unanswerable_rejected"] == pytest.approx(2 / 3)


def test_keyword_confidence_separates_on_and_off_topic():
    from src.abstain import confidence

    lexical = LexicalIndex(load_all(PATHS))
    assert confidence(lexical, "مدة الإجازة السنوية", law="14/2025") > 0.8
    assert confidence(lexical, "حساب نفقة الزوجة عند الطلاق", law="14/2025") < 0.37
    assert confidence(lexical, "how to renew a licence", law="14/2025") == 0.0
