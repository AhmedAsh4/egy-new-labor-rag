import json
from pathlib import Path

from scripts.build_calc_fixtures import CASES, OUT, build


def test_calc_fixtures_are_up_to_date():
    """The TypeScript port is checked against this file; rerun scripts.build_calc_fixtures after a change."""
    assert json.loads(Path(OUT).read_text(encoding="utf-8")) == build()


def test_fixtures_cover_every_function_and_assumption():
    cases = build()
    assert {c["fn"] for c in cases} == {"end_of_service", "notice", "annual_leave", "leave_pay", "overtime", "wages_due"}
    seen = {q for c in cases for q in c["expected"]["open_questions"]}
    assert {"hourly-wage", "partial-years", "leave-first-year", "worker-short-notice"} <= seen
    assert len(CASES) == len(cases)
