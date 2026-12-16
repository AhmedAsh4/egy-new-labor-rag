from decimal import Decimal as D

import pytest

from src.calculators import OPEN_QUESTIONS, annual_leave, daily_wage_from_monthly, end_of_service, notice, overtime


def ids(result):
    return {q.id for q in result.open_questions}


# --- end of service -----------------------------------------------------------


def test_fixed_term_employer_one_month_per_year():
    r = end_of_service(6000, 4, "fixed_term_employer")
    assert r.amount == D("24000.00")
    assert r.articles == ["154"]
    assert {"art154-scope", "partial-years", "wage-basis"} <= ids(r)


def test_unlawful_dismissal_is_a_two_month_minimum():
    r = end_of_service(6000, 3, "unlawful_dismissal")
    assert r.amount == D("36000.00") and r.is_minimum
    assert r.articles == ["165"]


def test_economic_tiers_after_five_years():
    r = end_of_service(1000, 8, "economic")
    assert [s.amount for s in r.steps] == [D("5000.00"), D("4500.00")]
    assert r.amount == D("9500.00")
    assert r.articles == ["241"]


def test_economic_under_five_years():
    assert end_of_service(1000, 3, "economic").amount == D("3000.00")


def test_after_sixty_tiers_and_insurance():
    r = end_of_service(2000, 7, "after_sixty", has_insurance_rights=False)
    assert r.amount == D("9000.00")  # 5 × 0.5 × 2000 + 2 × 2000
    assert end_of_service(2000, 7, "after_sixty", has_insurance_rights=True).amount == D("0.00")
    with pytest.raises(ValueError):
        end_of_service(2000, 7, "after_sixty")


def test_partial_years_used_as_given():
    assert end_of_service(1000, D("2.5"), "fixed_term_employer").amount == D("2500.00")


@pytest.mark.parametrize("bad", [-1, "nan", "abc"])
def test_rejects_bad_numbers(bad):
    with pytest.raises(Exception):
        end_of_service(bad, 1, "economic")


# --- notice -------------------------------------------------------------------


def test_employer_without_notice_owes_three_months():
    r = notice(5000, "employer")
    assert r.amount == D("15000.00")
    assert r.articles == ["156", "164"]
    assert r.extra["unserved_months"] == 3


def test_employer_partial_notice_owes_the_rest():
    assert notice(5000, "employer", notice_served_months=D("1.5")).amount == D("7500.00")
    assert notice(5000, "employer", notice_served_months=3).amount == D("0.00")


def test_longer_agreed_notice_and_no_shorter():
    r = notice(1000, "employer", agreed_notice_months=4)
    assert r.amount == D("4000.00") and "161" in r.articles
    with pytest.raises(ValueError, match="161"):
        notice(1000, "employer", agreed_notice_months=2)


def test_worker_leaving_early_is_a_todo_not_a_number():
    r = notice(1000, "worker", notice_served_months=1)
    assert r.amount == D("0.00")
    assert "worker-short-notice" in ids(r)
    assert "worker-short-notice" not in ids(notice(1000, "worker", notice_served_months=3))


# --- annual leave -------------------------------------------------------------


def test_leave_under_six_months_is_zero():
    r = annual_leave(D("0.4"), 30)
    assert r.amount == D("0.00") and r.extra["entitlement_days"] == 0


def test_leave_six_to_twelve_months_is_left_open():
    r = annual_leave(D("0.8"), 30, daily_wage=100)
    assert r.amount is None and r.extra["entitlement_days"] is None
    assert "leave-first-year" in ids(r)


@pytest.mark.parametrize(
    "kwargs, days",
    [
        (dict(service_years=2, age=30), 21),
        (dict(service_years=10, age=30), 30),
        (dict(service_years=3, age=30, years_all_employers=12), 30),
        (dict(service_years=3, age=51), 30),
        (dict(service_years=3, age=50), 21),
        (dict(service_years=3, age=30, disability=True), 45),
        (dict(service_years=3, age=30, hazardous_or_remote=True), 28),
        (dict(service_years=12, age=30, disability=True, hazardous_or_remote=True), 52),
    ],
)
def test_leave_entitlement(kwargs, days):
    assert annual_leave(**kwargs).extra["entitlement_days"] == days


def test_leave_value_of_unused_days():
    r = annual_leave(5, 35, days_taken=6, daily_wage=200)
    assert r.extra["remaining_days"] == 15
    assert r.amount == D("3000.00")
    assert r.articles == ["124", "125", "128"]
    assert {"daily-wage", "wage-basis"} <= ids(r)


def test_leave_value_lapses_after_written_refusal():
    assert annual_leave(5, 35, daily_wage=200, refused_leave_in_writing=True).amount == D("0.00")


def test_leave_without_daily_wage_has_days_but_no_amount():
    r = annual_leave(5, 35, days_taken=30)
    assert r.amount is None and r.extra["remaining_days"] == 0


# --- overtime -----------------------------------------------------------------


def test_overtime_day_and_night_rates():
    r = overtime(hourly_wage=40, day_hours=10, night_hours=4)
    assert [s.amount for s in r.steps] == [D("540.00"), D("272.00")]
    assert r.amount == D("812.00") and r.is_minimum
    assert "hourly-wage" in ids(r)


def test_rest_day_and_holiday_work():
    r = overtime(hourly_wage=40, rest_days_worked=2, holiday_days_worked=1, daily_wage=300)
    assert [s.amount for s in r.steps] == [D("600.00"), D("600.00")]
    assert r.articles == ["120", "121", "129"]
    assert {"rest-day-pay", "daily-wage"} <= ids(r)


def test_rest_day_needs_daily_wage():
    with pytest.raises(ValueError):
        overtime(hourly_wage=40, rest_days_worked=1)


def test_daily_wage_helper_uses_thirty_days():
    assert daily_wage_from_monthly(9000) == 300


def test_every_open_question_cites_an_article():
    for q in OPEN_QUESTIONS.values():
        assert q.articles and q.kind in {"todo", "check"} and q.question
