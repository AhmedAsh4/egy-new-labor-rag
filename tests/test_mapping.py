import json

import numpy as np

from src.corpus import Article
import pytest

from src.mapping import (
    MIN_SIMILARITY,
    PENALTY_SECTION,
    ModelChain,
    Mapping,
    PacedJudge,
    QuotaExhausted,
    build_mapping,
    cited_numbers,
    diff_segments,
    parse_judgement,
)
from src.mapping import _retry_after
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


JUDGE_ALL = (0.0, 1.01)  # check band that sends every pair to the LLM


def test_llm_verdict_wins_over_the_threshold_inside_the_check_band():
    articles = {a.id: a for a in NEW + OLD}
    judge = FakeJudge(['{"match": "12/2003:200", "relation": "amended"}'] * 3)
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=3, min_similarity=0.99, check_band=JUDGE_ALL)
    assert all(p.old_id == "12/2003:200" for p in m.pairs)
    assert m.meta["check_band"] == list(JUDGE_ALL) and m.meta["llm_checks"] == 3


def test_llm_only_checks_unsure_pairs():
    # fake scores: article 11 -> 0.97 (confident), 10 -> 0.82 (in the band), 12 -> 0.10 (below the floor)
    articles = {a.id: a for a in NEW + OLD}
    judge = FakeJudge(['{"match": "12/2003:47", "relation": "amended", "confidence": 0.9}'])
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=2)
    by = {p.new_id: p for p in m.pairs}
    assert len(judge.prompts) == 1 and "Article 10" in judge.prompts[0]
    assert (by["10"].relation, by["10"].method) == ("amended", "embedding+llm")
    assert (by["11"].relation, by["11"].old_id, by["11"].method) == ("unverified", "12/2003:118", "embedding-only")
    assert by["12"].relation == "unpaired" and by["12"].old_id is None
    assert m.meta["llm_checks"] == 1 and m.meta["llm_pending"] == 0


def test_confident_pair_is_checked_when_a_better_match_took_its_old_article():
    twin = art("13", "14/2025", 13, "يستحق العامل إجازة سنوية مدتها واحد وعشرون يوما بأجر كامل")  # same text as old 47
    articles = {a.id: a for a in NEW + OLD + [twin]}
    judge = FakeJudge(['{"match": null, "relation": "new"}'])
    m = build_mapping(articles, index_for(NEW + OLD + [twin]), llm=judge, k=2, check_band=(0.70, 0.80))
    by = {p.new_id: p for p in m.pairs}
    # 10 scores 0.82 (confident with this band) but 13 is a better match for old 47, so only 10 is checked
    assert len(judge.prompts) == 1 and "Article 10" in judge.prompts[0]
    assert by["10"].relation == "new" and by["10"].old_id is None
    assert (by["13"].old_id, by["13"].method) == ("12/2003:47", "embedding-only")


def test_llm_check_confirms_amends_and_marks_new():
    articles = {a.id: a for a in NEW + OLD}
    judge = FakeJudge(
        [
            '{"match": "12/2003:47", "relation": "amended", "summary_ar": "المدة تغيرت", "summary_en": "Days changed", "confidence": 0.9}',
            'Sure: {"match": "12/2003:118", "relation": "same", "summary_ar": "", "summary_en": "", "confidence": 0.95}',
            '{"match": null, "relation": "new", "summary_ar": "جديدة", "summary_en": "New", "confidence": 0.8}',
        ]
    )
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=2, check_band=JUDGE_ALL)
    by = {p.new_id: p for p in m.pairs}
    assert (by["10"].relation, by["10"].old_id, by["10"].method) == ("amended", "12/2003:47", "embedding+llm")
    assert by["11"].relation == "same"
    assert by["12"].old_id is None and by["12"].relation == "new"
    assert m.removed_old == ["12/2003:200"]
    assert "Article 10" in judge.prompts[0]


def test_bad_llm_reply_keeps_the_similarity_pair():
    articles = {a.id: a for a in NEW + OLD}
    judge = FakeJudge(["no idea", '{"match": "12/2003:999", "relation": "same"}', "{bad json"])
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=2, min_similarity=0.0, check_band=JUDGE_ALL)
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


def penalty(id_, law, n, text):
    a = art(id_, law, n, text)
    a.sections = ["الكتاب السادس", PENALTY_SECTION]
    return a


def test_cited_numbers():
    text = "يعاقب كل من يخالف أحكام المواد (٢٧ ، ٥٣ ، ١٣٥/ فقرة ثانية ، ٨٢/البندين ١ و٢) بغرامة"
    assert cited_numbers(text) == [27, 53, 135, 82]
    assert cited_numbers("الفقرة الثانية من المادة (13) والمادة (24)") == [13, 24]
    assert cited_numbers("بغرامة لا تقل عن خمسمائة جنيه") == []


PENALTY_TEXT = "يعاقب صاحب العمل الذي يخالف أحكام المواد بغرامة لا تقل عن ألف جنيه"
NEW_PEN = penalty("280", "14/2025", 280, PENALTY_TEXT.replace("المواد", "المواد (١٠ ، ١١)"))
OLD_PEN = [
    penalty("12/2003:240", "12/2003", 240, "يعاقب بغرامة كل من يخالف حكم المادة (200)"),
    penalty("12/2003:247", "12/2003", 247, "يعاقب بغرامة كل من يخالف أحكام المادتين (47) و (118)"),
    # same wording as the new penalty article but punishes something else: the embedding favours it
    penalty("12/2003:250", "12/2003", 250, PENALTY_TEXT.replace("المواد", "المواد (200)")),
]


def test_penalty_articles_pair_through_the_articles_they_punish():
    arts = NEW + OLD + [NEW_PEN] + OLD_PEN
    articles = {a.id: a for a in arts}
    m = build_mapping(articles, index_for(arts), llm=None, k=2)
    pen = m.by_new("280")
    assert pen.candidates[0].id == "12/2003:247"  # cites old 47 and 118, the old counterparts of new 10 and 11
    assert (pen.old_id, pen.relation, pen.method) == ("12/2003:247", "unverified", "citations")
    # penalty and non-penalty articles never pair with each other
    assert all(not c.id.endswith(("240", "247", "250")) for p in m.pairs if p.new_id != "280" for c in p.candidates)


def test_penalty_without_citations_is_unpaired_without_an_llm():
    lone = penalty("298", "14/2025", 298, "يعاقب بالحبس كل من يمتنع عن تنفيذ حكم")
    arts = NEW + OLD + [lone] + OLD_PEN
    m = build_mapping({a.id: a for a in arts}, index_for(arts), llm=None, k=2)
    assert m.by_new("298").relation == "unpaired"


def test_penalty_articles_are_sent_to_the_llm():
    arts = NEW + OLD + [NEW_PEN] + OLD_PEN
    judge = FakeJudge(['{"match": "12/2003:247", "relation": "amended"}'] * 5)
    m = build_mapping({a.id: a for a in arts}, index_for(arts), llm=judge, k=2)
    assert "Article 280" in judge.prompts[-1] and "[12/2003:247]" in judge.prompts[-1]
    assert m.by_new("280").method == "citations+llm"


class QuotaJudge(FakeJudge):
    """Answers `allowed` calls, then reports the daily limit."""

    def __init__(self, replies, allowed):
        super().__init__(replies)
        self.allowed = allowed

    def invoke(self, prompt):
        if len(self.prompts) >= self.allowed:
            raise QuotaExhausted("requests per day")
        return super().invoke(prompt)


def test_quota_stop_keeps_fallbacks_and_resumes_from_the_cache():
    articles = {a.id: a for a in NEW + OLD}
    saved = {}
    first = QuotaJudge(['{"match": "12/2003:47", "relation": "amended"}'], allowed=1)
    m = build_mapping(articles, index_for(NEW + OLD), llm=first, k=2, check_band=JUDGE_ALL, on_reply=saved.__setitem__)
    by = {p.new_id: p for p in m.pairs}
    assert by["10"].method == "embedding+llm"
    assert by["11"].method == "embedding-only" and by["11"].relation == "unverified"  # 0.97: kept without a check
    assert by["12"].relation == "unpaired"  # 0.10: dropped without a check
    assert m.meta["llm_pending"] == 2 and len(saved) == 1

    second = FakeJudge(['{"match": "12/2003:118", "relation": "same"}', '{"match": null, "relation": "new"}'])
    m2 = build_mapping(articles, index_for(NEW + OLD), llm=second, k=2, check_band=JUDGE_ALL, cache=dict(saved))
    assert len(second.prompts) == 2 and "Article 10" not in " ".join(second.prompts)
    assert m2.by_new("10").relation == "amended" and m2.meta["llm_pending"] == 0


class RateLimited(Exception):
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.status_code = 429
        self.response = type("Resp", (), {"headers": {"retry-after": retry_after} if retry_after else {}})()


class Flaky:
    def __init__(self, errors):
        self.errors = list(errors)
        self.calls = 0

    def invoke(self, prompt):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


class Clock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def sleep(self, s):
        self.slept.append(round(s, 2))
        self.now += s

    def __call__(self):
        return self.now


def test_paced_judge_spaces_calls_and_waits_out_short_limits():
    clock = Clock()
    judge = PacedJudge(Flaky([RateLimited("Rate limit reached on tokens per minute", "7")]), pace=20, sleep=clock.sleep, clock=clock)
    assert judge.invoke("p") == "ok"  # 429, waits 7 s, retries
    assert judge.invoke("p") == "ok"
    assert clock.slept == [8.0, 12.0, 20.0]  # retry-after plus a 1 s margin, then the pace


def test_paced_judge_stops_at_the_daily_limit():
    clock = Clock()
    daily = PacedJudge(Flaky([RateLimited("Rate limit reached on requests per day (RPD)", "30")]), sleep=clock.sleep, clock=clock)
    with pytest.raises(QuotaExhausted):
        daily.invoke("p")
    long_wait = PacedJudge(Flaky([RateLimited("Rate limit reached", "3600")]), sleep=clock.sleep, clock=clock)
    with pytest.raises(QuotaExhausted):
        long_wait.invoke("p")
    other = PacedJudge(Flaky([ValueError("boom")]), sleep=clock.sleep, clock=clock)
    with pytest.raises(ValueError):
        other.invoke("p")


def test_batched_checks_use_fewer_requests_and_retry_only_bad_items():
    articles = {a.id: a for a in NEW + OLD}
    saved, failures = {}, []
    batch = FakeJudge(
        [
            '{"results": [{"article": "10", "match": "12/2003:47", "relation": "amended"},'
            ' {"article": "11", "match": "12/2003:999", "relation": "same"}]}',
            '{"match": null, "relation": "new"}',  # a batch of one uses the single-article prompt
            '{"match": "12/2003:118", "relation": "same"}',  # 11 asked again alone in the same run
        ]
    )
    m = build_mapping(
        articles, index_for(NEW + OLD), llm=batch, k=2, check_band=JUDGE_ALL, batch_size=2,
        on_reply=saved.__setitem__, on_failure=lambda ids, text: failures.append(ids), min_similarity=0.0,
    )
    assert len(batch.prompts) == 3
    assert "new article id 10" in batch.prompts[0] and "new article id 11" in batch.prompts[0]
    assert "Article 11" in batch.prompts[2] and "new article id" not in batch.prompts[2]
    assert failures == [["11"]]
    assert all(p.method == "embedding+llm" for p in m.pairs) and len(saved) == 3

    again = FakeJudge([])
    m2 = build_mapping(articles, index_for(NEW + OLD), llm=again, k=2, check_band=JUDGE_ALL, batch_size=2, cache=dict(saved))
    assert again.prompts == [] and m2.by_new("11").relation == "same"


def test_unusable_replies_are_counted_and_asked_again_next_run():
    articles = {a.id: a for a in NEW + OLD}
    saved, failures = {}, []
    bad = FakeJudge(
        ['{"results": [{"article": "10", "match": "12/2003:47", "relation": "amended"}, {"article": "11"']
        + ["not json"] * 20
    )
    m = build_mapping(
        articles, index_for(NEW + OLD), llm=bad, k=2, check_band=JUDGE_ALL, batch_size=2,
        on_reply=saved.__setitem__, on_failure=lambda ids, text: failures.append(ids), min_similarity=0.0,
    )
    assert m.meta["llm_unanswered"] >= 1 and m.meta["llm_pending"] == 0
    assert all(ids for ids in failures)
    assert len(saved) == m.meta["llm_checks"] - m.meta["llm_unanswered"]

    again = FakeJudge(['{"match": null, "relation": "new"}'] * 20)
    m2 = build_mapping(
        articles, index_for(NEW + OLD), llm=again, k=2, check_band=JUDGE_ALL, batch_size=1, cache=dict(saved), min_similarity=0.0,
    )
    assert len(again.prompts) == m.meta["llm_unanswered"] and m2.meta["llm_unanswered"] == 0


def test_lenient_verdicts():
    from src.mapping import Candidate

    cands = [Candidate("12/2003:9", 9, 0.8), Candidate("12/2003:7", 7, 0.7)]
    assert parse_judgement('{"match": "9", "relation": "Same"}', cands)["match"] == "12/2003:9"
    assert parse_judgement('{"match": 7, "relation": "amended"}', cands)["match"] == "12/2003:7"
    assert parse_judgement('{"match": "Article 9", "relation": "amended"}', cands)["match"] == "12/2003:9"
    assert parse_judgement('{"match": "12", "relation": "amended"}', cands) is None
    assert parse_judgement('{"match": null, "relation": "amended"}', cands) is None


class SchemaJudge(FakeJudge):
    def __init__(self, replies, refuse=False):
        super().__init__(replies)
        self.kwargs, self.refuse = [], refuse

    def invoke(self, prompt, **kwargs):
        self.kwargs.append(kwargs)
        if self.refuse and "response_format" in kwargs:
            raise ValueError("400 response_format json_schema not supported")
        return super().invoke(prompt)


def test_structured_requests_carry_a_strict_schema_of_ids():
    articles = {a.id: a for a in NEW + OLD}
    judge = SchemaJudge(['{"results": [{"article": "10", "match": "12/2003:47", "relation": "amended", "summary_ar": "", "summary_en": "", "confidence": 1},'
                         ' {"article": "11", "match": "12/2003:118", "relation": "same", "summary_ar": "", "summary_en": "", "confidence": 1}]}',
                         '{"match": null, "relation": "new", "summary_ar": "", "summary_en": "", "confidence": 1}'])
    build_mapping(articles, index_for(NEW + OLD), llm=judge, k=2, check_band=JUDGE_ALL, batch_size=2, structured=True)
    fmt = judge.kwargs[0]["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    item = fmt["json_schema"]["schema"]["properties"]["results"]["items"]
    assert item["properties"]["article"]["enum"] == ["10", "11"]
    assert set(item["properties"]["match"]["enum"]) == {"12/2003:47", "12/2003:118", None}
    assert item["additionalProperties"] is False and set(item["required"]) == set(item["properties"])
    single = judge.kwargs[1]["response_format"]["json_schema"]["schema"]
    assert "match" in single["properties"] and "results" not in single["properties"]


def test_refused_schema_falls_back_to_plain_requests():
    articles = {a.id: a for a in NEW + OLD}
    failures = []
    judge = SchemaJudge(['{"match": "12/2003:47", "relation": "amended"}', '{"match": "12/2003:118", "relation": "same"}',
                         '{"match": null, "relation": "new"}'], refuse=True)
    m = build_mapping(articles, index_for(NEW + OLD), llm=judge, k=2, check_band=JUDGE_ALL, structured=True,
                      on_failure=lambda ids, text: failures.append(text))
    assert all(p.method == "embedding+llm" for p in m.pairs)
    assert len(failures) == 1 and "refused" in failures[0]
    assert [bool(k) for k in judge.kwargs] == [True, False, False, False]
def test_retry_after_reads_groq_wait_text():
    assert _retry_after(RateLimited("Please try again in 690ms.")) == 0.69
    assert _retry_after(RateLimited("Please try again in 7.5s.")) == 7.5
    assert _retry_after(RateLimited("Please try again in 1m2.5s.")) == 62.5
    assert _retry_after(RateLimited("Please try again in 2h3m.")) == 7380
    assert _retry_after(RateLimited("no hint")) is None
    assert _retry_after(RateLimited("try again in 1s", "4")) == 4.0  # header wins


def test_paced_judge_waits_out_a_per_minute_token_limit_from_the_message():
    clock = Clock()
    msg = "Rate limit reached for model `openai/gpt-oss-120b` on tokens per minute (TPM): Limit 8000. Please try again in 690ms."
    judge = PacedJudge(Flaky([RateLimited(msg)]), pace=0, sleep=clock.sleep, clock=clock)
    assert judge.invoke("p") == "ok"
    assert clock.slept == [1.69]


class Named:
    def __init__(self, name, fail_after):
        self.name, self.fail_after, self.calls = name, fail_after, 0

    def invoke(self, prompt):
        if self.calls >= self.fail_after:
            raise QuotaExhausted("requests per day")
        self.calls += 1
        return type("R", (), {"content": '{"match": null, "relation": "new"}', "response_metadata": {"model_name": self.name}})()


def test_model_chain_switches_to_the_second_model_and_records_who_checked():
    big, small = Named("openai/gpt-oss-120b", 1), Named("openai/gpt-oss-20b", 5)
    chain = ModelChain([big, small], ["120b", "20b"], log=lambda *_: None)
    articles = {a.id: a for a in NEW + OLD}
    m = build_mapping(articles, index_for(NEW + OLD), llm=chain, k=2, check_band=JUDGE_ALL)
    models = [p.llm_model for p in sorted(m.pairs, key=lambda p: p.new_number)]
    assert models == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"]
    assert m.meta["llm_pending"] == 0
    with pytest.raises(QuotaExhausted):
        ModelChain([Named("a", 0)], log=lambda *_: None).invoke("p")
