import json
from pathlib import Path

import pytest

from scripts.build_search_index import CASE_QUERIES, build, cases
from src.corpus import load_chunks
from src.lexical import LexicalIndex, normalize_search, stem, tokenize
from src.rag import DEFAULT_CHUNKS, LaborRAG
from tests.fakes import FakeEmbedder

ROOT = Path(__file__).resolve().parent.parent
PATHS = [ROOT / p for p in DEFAULT_CHUNKS]
PUBLIC = ROOT / "frontend/public/search-index.json"
CASES = ROOT / "tests/data/search_cases.json"


@pytest.fixture(scope="module")
def index():
    return LexicalIndex([a for p in PATHS for a in load_chunks(p)])


def test_normalization():
    assert normalize_search("الإجـــازةُ السنويّة ١٢٤") == "الاجازه السنويه 124"
    assert normalize_search("مُستشفى") == "مستشفي"


@pytest.mark.parametrize(
    "word, root",
    [("والأجور", "اجور"), ("بالعامل", "عامل"), ("الإجازات", "اجاز"), ("السنوية", "سنو"), ("وقت", "وقت"), ("leave", "leave")],
)
def test_light_stemming(word, root):
    assert stem(normalize_search(word)) == root


def test_stopwords_and_dialect_fillers_dropped():
    assert tokenize("في من على") == []
    assert tokenize("ازاي احسب الإجازة") == ["احسب", "اجاز"]


@pytest.mark.parametrize(
    "query, law, expected",
    [
        ("مهلة الإخطار إنهاء العقد غير محدد المدة", "14/2025", "164"),
        ("ساعات العمل الإضافية الليلية", "14/2025", "121"),
        ("إجازة الوضع للمرأة العاملة", "14/2025", "54"),
        ("التعويض عن إنهاء العقد دون مبرر مشروع", "12/2003", "12/2003:122"),
    ],
)
def test_finds_the_right_article(index, query, law, expected):
    assert index.search(query, 3, law=law)[0].id == expected


def test_law_filter(index):
    assert {h.law for h in index.search("مهلة الإخطار", 20, law="12/2003")} == {"12/2003"}
    assert {h.law for h in index.search("مهلة الإخطار", 40)} == {"12/2003", "14/2025"}


def test_committed_browser_index_is_up_to_date():
    assert json.loads(PUBLIC.read_text(encoding="utf-8")) == json.loads(json.dumps(build(PATHS)))


def test_committed_cases_match_python():
    assert json.loads(CASES.read_text(encoding="utf-8")) == cases(PATHS)
    assert len(CASE_QUERIES) >= 8


def test_backend_defaults_to_lexical_without_keys(monkeypatch, tmp_path):
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("SEARCH_BACKEND", raising=False)
    rag = LaborRAG(PATHS)  # the committed bge-m3 index exists, but no keys to embed queries
    assert rag.backend == "lexical" and rag.ready
    assert rag.retrieve("الأجر الإضافي", k=1)[0].article.id == "121"


def test_backend_is_hybrid_with_keys_and_index(new_law_index):
    rag = LaborRAG(ROOT / DEFAULT_CHUNKS[0], new_law_index, embedder=FakeEmbedder())
    assert rag.backend == "hybrid"
    assert LaborRAG(ROOT / DEFAULT_CHUNKS[0], new_law_index, embedder=FakeEmbedder(), backend="semantic").backend == "semantic"


def test_backend_can_be_forced(monkeypatch, tmp_path):
    monkeypatch.setenv("SEARCH_BACKEND", "lexical")
    assert LaborRAG(PATHS, embedder=FakeEmbedder()).backend == "lexical"
    forced = LaborRAG(PATHS, tmp_path / "none.npz", backend="semantic")
    assert forced.backend == "semantic" and not forced.ready
    with pytest.raises(ValueError):
        LaborRAG(PATHS, backend="vector")


def test_content_words_whose_stem_is_a_stopword_are_kept():
    from src.lexical import tokenize

    # هيئة -> هييه -> هي, مائة -> مايه -> ما, فئات -> فيات -> في: the stems equal stopwords
    for word in ["هيئة", "الهيئات", "بالمائة", "الفئات", "الغير", "معين", "ودية"]:
        assert tokenize(word), word


def test_function_words_with_clitics_are_dropped():
    from src.lexical import is_stopword, tokenize

    assert tokenize("وذلك فيها منه عليه كلها وغيرها انها وكانت ولها فهو") == []
    assert not is_stopword("ودية") and not is_stopword("هيئة")
