import pytest

from src.corpus import OLD_LAW_ID, old_article_id, parse_old_law, validate_old_law
from tests.old_law_sample import OLD_SNIPPET


def test_parses_every_heading_style():
    arts = parse_old_law(OLD_SNIPPET)
    assert [a.number for a in arts] == [1, 2, 3, 4]
    assert [a.id for a in arts] == ["12/2003:1", "12/2003:2", "12/2003:3", "12/2003:4"]
    assert all(a.law == OLD_LAW_ID and a.kind == "article" for a in arts)
    assert arts[1].label_en == "Article 2 of Law 12/2003"
    assert arts[1].label_ar == "مادة (٢) من القانون رقم ١٢ لسنة ٢٠٠٣"
    assert arts[1].content.startswith("يستحق العامل إجازة سنوية")
    assert "مادة" not in arts[3].content.split()[0]


def test_text_before_the_first_article_is_dropped():
    arts = parse_old_law(OLD_SNIPPET)
    assert all("الكتاب الأول" not in a.content for a in arts)


def test_validate_reports_missing_numbers():
    arts = parse_old_law(OLD_SNIPPET)
    assert validate_old_law(arts, expected=6) == [5, 6]
    assert validate_old_law(arts, expected=4) == []


def test_validate_rejects_duplicates():
    arts = parse_old_law(OLD_SNIPPET + "\nمادة (٢)\nنص مكرر.\n")
    with pytest.raises(ValueError, match="Duplicate"):
        validate_old_law(arts, expected=4)


def test_old_article_id():
    assert old_article_id(47) == "12/2003:47"
