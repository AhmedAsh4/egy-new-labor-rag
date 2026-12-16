"""Each figure the calculators use must appear in the article they cite.

This guards against a rule drifting away from the law text in the repo. It
does not prove the reading is right: that is what the open questions are for.
"""

import re
from pathlib import Path

import pytest

from src.calculators import OPEN_QUESTIONS
from src.calculators.annual_leave import annual_leave
from src.calculators.end_of_service import end_of_service
from src.calculators.notice import notice
from src.calculators.overtime import overtime
from src.corpus import load_chunks

CHUNKS = Path(__file__).resolve().parent.parent / "data/files/chunks.json"
ARTICLES = {a.id: a for a in load_chunks(CHUNKS)}


def text(article_id):
    # Compare without spaces or diacritics: the extracted text splits some words ("كا ملة").
    return re.sub(r"[\s\u064b-\u0652]+", "", ARTICLES[article_id].content)


@pytest.mark.parametrize(
    "article, phrase",
    [
        ("2", "والشهرثلاثونيوما"),  # month = 30 days
        ("121", "(٣٥٪)عنساعةالعملالنهارية"),
        ("121", "(٧٠٪)عنساعةالعملالليلية"),
        ("121", "استحقالعاملمثلأجرهتعويضاعنهذااليوم"),
        ("129", "مثلىهذاالأجر"),
        ("1", "الليل:الفترةمابينغروبالشمسوشروقها"),
        ("124", "خمسةعشريومافىالسنةالأولى"),
        ("124", "واحدوعشرونيومااعتبارامنالسنةالثانية"),
        ("124", "ثلاثونيومالمنأمضىعشرسنواتكاملة"),
        ("124", "تجاوزتسنهخمسينعاما"),
        ("124", "خمسةوأربعونيوماللأشخاصذوىالإعاقةوالأقزام"),
        ("124", "بشرطأنيكونقدأمضىستةأشهر"),
        ("124", "بمقدارسبعةأيام"),
        ("125", "استحقالأجرالمقابللهذاالرصيد"),
        ("125", "رفضالعاملكتابةالقيامبالإجازةسقطحقه"),
        ("128", "تحسبالإجازةالعارضةمنالإجازةالسنوية"),
        ("156", "قبلالإنهاءبثلاثةأشهر"),
        ("161", "لايجوزالاتفاقعلىالإعفاءمنشرطالإخطارأوتخفيضمدته"),
        ("164", "يعادلأجرهعنمدةالمهلة،أوالجزءالباقىمنها"),
        ("154", "مكافأةتعادلأجرشهرعنكلسنةمنسنواتالخدمة"),
        ("165", "بمالايقلعنأجرشهرينعنكلسنةمنسنواتالخدمة"),
        ("168", "بمثابةإنهاءللعقدمنجانبصاحبالعملبغيرمبررمشروع"),
        ("172", "أجرنصفشهرعنكلسنةمنالسنواتالخمسالأولى"),
        ("241", "أجرشهرعنكلسنةمنالسنواتالخمسالأولى"),
        ("241", "وشهرونصفالشهرعنكلسنةتجاوزذلك"),
    ],
)
def test_phrase_in_cited_article(article, phrase):
    assert phrase in text(article)


def test_every_cited_article_exists():
    results = [
        end_of_service(1, 6, c, has_insurance_rights=False)
        for c in ("fixed_term_employer", "unlawful_dismissal", "economic", "after_sixty")
    ] + [
        notice(1, "employer", agreed_notice_months=4),
        notice(1, "worker", notice_served_months=1),
        annual_leave(3, 30, hazardous_or_remote=True, daily_wage=1),
        overtime(1, 1, 1, 1, 1, daily_wage=1),
    ]
    cited = {a for r in results for a in r.articles} | {a for q in OPEN_QUESTIONS.values() for a in q.articles}
    assert cited <= set(ARTICLES)
