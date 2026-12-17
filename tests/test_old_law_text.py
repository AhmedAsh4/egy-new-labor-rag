"""Checks on the committed Law 12/2003 text (Manshurat copy, amended to Law 180/2008)."""

import json
from pathlib import Path

import pytest

from src.corpus import EXPECTED_OLD_ISSUANCE_ARTICLES, EXPECTED_OLD_LAW_ARTICLES, load_chunks, parse_old_law, validate_old_law

ROOT = Path(__file__).resolve().parent.parent
TEXT = ROOT / "data/files/old_law/law-12-2003.txt"
CHUNKS = ROOT / "data/files/chunks_12_2003.json"
PAIRS = json.loads((Path(__file__).parent / "data/hand_checked_pairs.json").read_text(encoding="utf-8"))["pairs"]


@pytest.fixture(scope="module")
def old():
    return {a.id: a for a in parse_old_law(TEXT.read_text(encoding="utf-8"))}


def test_counts_and_no_gaps(old):
    arts = [a for a in old.values() if a.kind == "article"]
    iss = [a for a in old.values() if a.kind == "issuance"]
    assert len(arts) == EXPECTED_OLD_LAW_ARTICLES == 257
    assert len(iss) == EXPECTED_OLD_ISSUANCE_ARTICLES == 8
    assert validate_old_law(list(old.values())) == []


def test_ids_and_labels(old):
    assert "12/2003:issuance-8" in old and "12/2003:1" in old and "12/2003:257" in old
    assert old["12/2003:47"].label_en == "Article 47 of Law 12/2003"
    assert old["12/2003:issuance-1"].content == "يعمل بأحكام قانون العمل المرافق."


def test_repeated_articles_kept_once(old):
    # 91 and 191 appear twice in the source with identical text
    assert sum(1 for a in old.values() if a.number == 91 and a.kind == "article") == 1
    assert sum(1 for a in old.values() if a.number == 191 and a.kind == "article") == 1


def test_heading_with_trailing_dot(old):
    assert old["12/2003:223"].content.startswith("ينشأ بالوزارة المختصة صندوق")


def test_signature_and_section_lines_are_not_article_text(old):
    assert "حسني مبارك" not in old["12/2003:257"].content
    assert all("الكتاب الثاني -" not in a.content for a in old.values())
    assert all(not line.strip(" .") == "" for a in old.values() for line in a.content.split("\n"))


def test_sections(old):
    assert old["12/2003:1"].sections == ["الكتاب الأول: التعاريف والأحكام العامة", "الباب الأول: التعاريف"]
    assert old["12/2003:110"].sections[-1] == "الباب السابع: انقضاء علاقة العمل"
    assert old["12/2003:90"].sections[-1].startswith("الفصل الثانى: تشغيل النساء")


def test_committed_chunks_match_the_text(old):
    assert {a.id: a.content for a in load_chunks(CHUNKS)} == {i: a.content for i, a in old.items()}


@pytest.mark.parametrize("pair", PAIRS, ids=[p["old"] for p in PAIRS])
def test_hand_checked_old_articles_exist_with_their_subject(old, pair):
    assert pair["old"] in old
    assert pair["old_text_contains"] in old[pair["old"]].content
