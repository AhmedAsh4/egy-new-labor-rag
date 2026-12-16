import json

import numpy as np

from src.corpus import Article
from src.mapping import MIN_SIMILARITY, Mapping, build_mapping, diff_segments, parse_judgement
from src.vector_index import VectorIndex
from tests.fakes import FakeEmbedder


def art(id_, law, n, text):
    return Article(id=id_, law=law, kind="article", number=n, label_ar="", label_en=f"Article {n}", content=text)


NEW = [
    art("10", "14/2025", 10, "يستحق العامل إجازة سنوية مدتها خمسة عشر يوما بأجر كامل"),
    art("11", "14/2025", 11, "إذا أنهى صاحب العمل العقد دون مهلة الإخطار يؤدي للعامل أجره عن مدة المهلة"),
    art("12", "14/2025", 12, "تنشأ منصة رقمية لتسجيل عقود العمل إلكترونيا"),
]
OLD = [
    art("12/2003:47", "12/2003", 47, "يستحق العامل إجازة سنوية مدتها واحد وعشرون يوما بأجر كامل"),
    art("12/2003:118", "12/2003", 118, "إذا أنهى صاحب العمل العقد دون مراعاة مهلة الإخطار يؤدي للعامل أجره عن مدة المهلة"),
    art("12/2003:200", "12/2003", 200, "تختص المحكمة العمالية بنظر المنازعات"),
]


def index_for(articles):
    vecs = FakeEmbedder().embed([a.content for a in articles])
    return VectorIndex([a.id for a in articles], [a.law for a in articles], vecs, "fake")


class FakeJudge:
    def __init__(self, replies):
        self.replies = replies
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return type("R", (), {"content": self.replies.pop(0)})()


def test_similarity_only_mapping():
    articles = {a.id: a for a in NEW + OLD}
    m = build_mapping(articles, index_for(NEW + OLD), llm=None, k=2, min_similarity=0.0)
    by = {p.new_id: p for p in m.pairs}
    assert by["10"].old_id == "12/2003:47"
    assert by["11"].old_id == "12/2003:118"
    assert all(p.relation == "unverified" and p.method == "embedding-only" for p in m.pairs)
    assert all(not p.checked_by_hand for p in m.pairs)
    assert m.meta["llm_checked"] is False


def test_weak_matches_are_left_unpaired_without_an_llm():
    articles = {a.id: a for a in NEW + OLD}
    m = build_mapping(articles, index_for(NEW + OLD), llm=None, k=2)  # default MIN_SIMILARITY
    by = {p.new_id: p for p in m.pairs}
    assert by["11"].relation == "unverified" and by["11"].old_id == "12/2003:118"
    # article 12 shares no words with any old article
    assert by["12"].relation == "unpaired"
    assert by["12"].old_id is None and by["12"].similarity is None
    assert by["12"].candidates, "candidates stay in the file for review"
    assert m.meta["min_similarity"] == MIN_SIMILARITY
    assert "12/2003:200" in m.removed_old


def test_threshold_is_ignored_when_the_llm_judges():
    articles = {a.id: a for a in NEW + OLD}
    judge = FakeJudge(['{"match": "12/2003:200", "relation": "amended"}'] * 3)
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=3, min_similarity=0.99)
    assert all(p.old_id == "12/2003:200" for p in m.pairs) and m.meta["min_similarity"] is None


def test_llm_check_confirms_amends_and_marks_new():
    articles = {a.id: a for a in NEW + OLD}
    judge = FakeJudge(
        [
            '{"match": "12/2003:47", "relation": "amended", "summary_ar": "المدة تغيرت", "summary_en": "Days changed", "confidence": 0.9}',
            'Sure: {"match": "12/2003:118", "relation": "same", "summary_ar": "", "summary_en": "", "confidence": 0.95}',
            '{"match": null, "relation": "new", "summary_ar": "جديدة", "summary_en": "New", "confidence": 0.8}',
        ]
    )
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=2)
    by = {p.new_id: p for p in m.pairs}
    assert (by["10"].relation, by["10"].old_id, by["10"].method) == ("amended", "12/2003:47", "embedding+llm")
    assert by["11"].relation == "same"
    assert by["12"].old_id is None and by["12"].relation == "new"
    assert m.removed_old == ["12/2003:200"]
    assert "Article 10" in judge.prompts[0]


def test_bad_llm_reply_keeps_the_similarity_pair():
    articles = {a.id: a for a in NEW + OLD}
    judge = FakeJudge(["no idea", '{"match": "12/2003:999", "relation": "same"}', "{bad json"])
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=2)
    assert all(p.method == "embedding-only" and p.relation == "unverified" for p in m.pairs)


def test_parse_judgement_validation():
    ids = ["a", "b"]
    assert parse_judgement('{"match": "a", "relation": "same"}', ids)["match"] == "a"
    assert parse_judgement('{"match": "c", "relation": "same"}', ids) is None
    assert parse_judgement('{"match": "a", "relation": "maybe"}', ids) is None
    assert parse_judgement('{"match": "a", "relation": "new"}', ids)["match"] is None
    assert parse_judgement('{"match": "a", "relation": "amended", "confidence": "high"}', ids)["confidence"] is None
    assert parse_judgement("nothing", ids) is None


def test_mapping_json_round_trip():
    articles = {a.id: a for a in NEW + OLD}
    m = build_mapping(articles, index_for(NEW + OLD), k=2, min_similarity=0.0)
    back = Mapping.from_json(m.to_json())
    assert back.by_new("10").old_id == m.by_new("10").old_id
    assert "11" in [p.new_id for p in back.by_old("12/2003:118")]
    assert json.loads(m.to_json())["pairs"][0]["checked_by_hand"] is False


def test_diff_segments():
    segs = diff_segments("مدتها واحد وعشرون يوما بأجر", "مدتها خمسة عشر يوما بأجر")
    assert segs == [
        {"kind": "same", "text": "مدتها"},
        {"kind": "del", "text": "واحد وعشرون"},
        {"kind": "ins", "text": "خمسة عشر"},
        {"kind": "same", "text": "يوما بأجر"},
    ]
    assert diff_segments("a b", "a b") == [{"kind": "same", "text": "a b"}]


def test_old_enactment_articles_are_never_candidates():
    iss = Article(
        id="12/2003:issuance-1", law="12/2003", kind="issuance", number=1, label_ar="", label_en="",
        content=NEW[0].content,  # identical text: would be the top hit if allowed
    )
    articles = {a.id: a for a in NEW + OLD + [iss]}
    m = build_mapping(articles, index_for(NEW + OLD + [iss]), k=2, min_similarity=0.0)
    assert all(c.id != iss.id for p in m.pairs for c in p.candidates)
    assert iss.id not in m.removed_old
