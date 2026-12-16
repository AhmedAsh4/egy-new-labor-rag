import numpy as np
import pytest

from src.vector_index import VectorIndex, corpus_fingerprint


def make_index():
    vectors = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0]], dtype=np.float32)
    return VectorIndex(["a", "b", "c", "d"], ["14/2025", "14/2025", "12/2003", "14/2025"], vectors, model="m", fingerprint="f")


def test_search_ranks_by_cosine():
    hits = make_index().search(np.array([2.0, 0.1, 0]), k=2)
    assert [h.id for h in hits] == ["a", "d"]
    assert hits[0].score == pytest.approx(0.9988, abs=1e-3)


def test_search_filters_by_law():
    idx = make_index()
    assert [h.id for h in idx.search(np.array([0, 0, 1.0]), k=1, law="12/2003")] == ["c"]
    assert [h.law for h in idx.search(np.array([0, 0, 1.0]), k=3, law="14/2025")] == ["14/2025"] * 3
    assert idx.search(np.array([0, 0, 1.0]), k=3, law="other") == []


def test_k_larger_than_index():
    assert len(make_index().search(np.array([1.0, 0, 0]), k=50)) == 4


def test_save_and_load_round_trip(tmp_path):
    idx = make_index()
    path = tmp_path / "index.npz"
    idx.save(path)
    loaded = VectorIndex.load(path)
    assert loaded.ids == idx.ids and loaded.model == "m" and loaded.fingerprint == "f"
    assert list(loaded.laws) == list(idx.laws)
    np.testing.assert_array_equal(loaded.vectors, idx.vectors)


def test_rejects_wrong_dimensions_and_duplicates():
    with pytest.raises(ValueError):
        make_index().search(np.array([1.0, 0]))
    with pytest.raises(ValueError):
        VectorIndex(["a", "a"], ["x", "x"], np.eye(2), model="m")


def test_fingerprint_changes_with_text():
    assert corpus_fingerprint(["a", "b"]) != corpus_fingerprint(["ab"])
