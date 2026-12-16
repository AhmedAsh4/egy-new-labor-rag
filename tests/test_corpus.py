import re
from pathlib import Path

import pytest

from src.corpus import load_chunks, load_law_text, normalize

ROOT = Path(__file__).resolve().parent.parent
TEXT = ROOT / "data/files/labor law.txt"
CHUNKS = ROOT / "data/files/chunks.json"


@pytest.fixture(scope="module")
def articles():
    return load_law_text(TEXT)


def test_splits_enactment_and_law_articles(articles):
    issuance = [a for a in articles if a.kind == "issuance"]
    law = [a for a in articles if a.kind == "article"]
    assert [a.number for a in issuance] == list(range(1, 14))
    assert [a.number for a in law] == list(range(1, 299))
    assert len({a.id for a in articles}) == 311


def test_enactment_articles_have_their_text(articles):
    by_id = {a.id: a for a in articles}
    assert by_id["issuance-1"].content.startswith("يعمل بأحكام هذا القانون والقانون المرافق")
    assert "عمال الخدمة المنزلية" in by_id["issuance-1"].content
    assert by_id["issuance-13"].content.startswith("ينشر هذا القانون فى الجريدة الرسمية")
    # the signature block is not part of the last enactment article
    assert "عبد الفتاح السيسى" not in by_id["issuance-13"].content
    assert by_id["issuance-11"].label_ar == "المادة الحادية عشرة من مواد الإصدار"


def test_text_is_normalized(articles):
    for a in articles:
        assert not any(0xFB50 <= ord(c) <= 0xFEFF for c in a.content), a.id
        assert "\u0640" not in a.content
        assert "الجريدة الرسمية – العدد" not in a.content
        assert not re.search(r"[۰-۹\ue000-\uf8ff]", a.content)


def test_section_headings_move_to_the_next_article(articles):
    by_id = {a.id: a for a in articles}
    assert "الفصل" not in by_id["123"].content.split("\n")[-1]
    assert by_id["124"].sections[-1] == "الفصل الخامس: الإجازات"
    assert by_id["1"].sections == ["الكتاب الأول: التعاريف والأحكام العامة", "الباب الأول: التعاريف"]
    assert by_id["242"].sections == ["الكتاب الرابع: السلامة والصحة المهنية وتأمين بيئة العمل"]


def test_committed_chunks_match_the_text(articles):
    assert [a.to_dict() for a in load_chunks(CHUNKS)] == [a.to_dict() for a in articles]


def test_normalize_joins_extraction_splits():
    assert normalize("ف ى عقود") == "فى عقود"
    assert normalize("وفق ً ا لأحكام") == "وفقًا لأحكام"
    assert normalize("ﺍﻟﻤﺎﺩﺓ") == "المادة"
    assert normalize("۱۲") == "١٢"
