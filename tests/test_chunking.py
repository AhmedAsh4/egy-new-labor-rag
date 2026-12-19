from pathlib import Path

import pytest

from scripts.build_index import existing, load_all
from src.chunking import approx_tokens, split_all, split_article
from src.rag import DEFAULT_CHUNKS

ROOT = Path(__file__).resolve().parent.parent
ARTICLES = {a.id: a for a in load_all(existing([ROOT / c for c in DEFAULT_CHUNKS]))}


def test_short_article_is_one_chunk_with_the_article_id():
    a = ARTICLES["124"]
    (c,) = split_article(a, max_tokens=10_000)
    assert c.id == c.parent == "124" and c.text.endswith(a.content)


def test_long_article_is_split_into_overlapping_windows_that_fit():
    a = ARTICLES["1"]  # definitions, ~1,270 words
    chunks = split_article(a, max_tokens=512, overlap=64, prefix="passage: ")
    assert len(chunks) >= 3
    assert [c.id for c in chunks] == [f"1#{i}" for i in range(1, len(chunks) + 1)]
    assert {c.parent for c in chunks} == {"1"}
    for c in chunks:
        assert approx_tokens("passage: " + c.text) <= 512
        assert c.text.startswith(a.label_ar)
    # consecutive windows overlap, and together they cover every word
    words = a.content.split()
    bodies = [c.text.split("\n", 1)[1].split() for c in chunks]
    for x, y in zip(bodies, bodies[1:]):
        assert x[-1] in y[:40]
    assert bodies[0][0] == words[0] and bodies[-1][-1] == words[-1]


def test_every_article_keeps_its_parent():
    chunks = split_all(list(ARTICLES.values()), max_tokens=200, overlap=32)
    assert {c.parent for c in chunks} == set(ARTICLES)
    assert len(chunks) > len(ARTICLES)


def test_budget_too_small_is_an_error():
    with pytest.raises(ValueError):
        split_article(ARTICLES["1"], max_tokens=20, overlap=64)
