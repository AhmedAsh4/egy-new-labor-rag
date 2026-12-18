"""Record the Python calculators' results for the TypeScript port to reproduce.

Writes tests/data/calc_cases.json. frontend/src/lib/law/__tests__ replays
every case and must get the same amounts, step amounts, articles, open
questions and extra values. tests/test_calc_fixtures.py fails if the file is
out of date, so rerun this after changing a calculator:

    python -m scripts.build_calc_fixtures
"""

import json
from decimal import Decimal
from pathlib import Path

from src.calculators import CalcResult, annual_leave, end_of_service, leave_pay, notice, overtime, wages_due

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests/data/calc_cases.json"

FUNCTIONS = {
    "end_of_service": end_of_service,
    "notice": notice,
    "annual_leave": annual_leave,
    "leave_pay": leave_pay,
    "overtime": overtime,
    "wages_due": wages_due,
}

# Inputs are strings so both sides parse the same decimal values.
CASES: list[tuple[str, dict]] = [
    ("end_of_service", {"monthly_wage": "6000", "service_years": "4", "case": "fixed_term_employer"}),
    ("end_of_service", {"monthly_wage": "6000", "service_years": "4", "service_months": "6", "case": "fixed_term_employer"}),
    ("end_of_service", {"monthly_wage": "7350.5", "service_years": "3", "service_months": "5", "case": "unlawful_dismissal"}),
    ("end_of_service", {"monthly_wage": "1000", "service_years": "8", "case": "economic"}),
    ("end_of_service", {"monthly_wage": "1000", "service_years": "7", "service_months": "3", "case": "economic"}),
    ("end_of_service", {"monthly_wage": "4321", "service_years": "2", "service_months": "11", "case": "economic"}),
    ("end_of_service", {"monthly_wage": "9000", "service_years": "6", "service_months": "1", "case": "after_sixty", "has_insurance_rights": False}),
    ("end_of_service", {"monthly_wage": "9000", "service_years": "3", "case": "after_sixty", "has_insurance_rights": True}),
    ("end_of_service", {"monthly_wage": "5000", "service_years": "4.125", "case": "unlawful_dismissal"}),
    ("notice", {"monthly_wage": "6000", "ended_by": "employer"}),
    ("notice", {"monthly_wage": "6000", "ended_by": "employer", "notice_served_months": "1.5"}),
    ("notice", {"monthly_wage": "1000", "ended_by": "employer", "agreed_notice_months": "4"}),
    ("notice", {"monthly_wage": "1000", "ended_by": "worker", "notice_served_months": "1"}),
    ("notice", {"monthly_wage": "1000", "ended_by": "worker", "notice_served_months": "3"}),
    ("notice", {"monthly_wage": "1000", "ended_by": "worker", "employer_waived": True}),
    ("annual_leave", {"service_years": "0.4", "age": "30"}),
    ("annual_leave", {"service_years": "0.75", "age": "30", "daily_wage": "100"}),
    ("annual_leave", {"service_years": "0.5833", "age": "52", "daily_wage": "333.33"}),
    ("annual_leave", {"service_years": "2", "age": "30", "days_taken": "6", "daily_wage": "300"}),
    ("annual_leave", {"service_years": "3", "age": "51"}),
    ("annual_leave", {"service_years": "3", "age": "30", "years_all_employers": "12", "hazardous_or_remote": True, "daily_wage": "250"}),
    ("annual_leave", {"service_years": "12", "age": "30", "disability": True, "days_taken": "60", "daily_wage": "200"}),
    ("annual_leave", {"service_years": "5", "age": "35", "daily_wage": "200", "refused_leave_in_writing": True}),
    ("leave_pay", {"days": "7", "daily_wage": "300"}),
    ("leave_pay", {"days": "8", "daily_wage": "333.3333333333333333333333333"}),
    ("overtime", {"hourly_wage": "40", "day_hours": "10", "night_hours": "4"}),
    ("overtime", {"monthly_wage": "9600", "day_hours": "10"}),
    ("overtime", {"monthly_wage": "10000", "day_hours": "10", "night_hours": "3", "rest_days_worked": "1", "holiday_days_worked": "2"}),
    ("overtime", {"monthly_wage": "7777", "night_hours": "13"}),
    ("overtime", {"hourly_wage": "40", "rest_days_worked": "2", "holiday_days_worked": "1", "daily_wage": "300"}),
    ("wages_due", {"monthly_wage": "9000", "days": "12"}),
    ("wages_due", {"monthly_wage": "10000", "days": "7"}),
]


def _s(v):
    return None if v is None else str(v)


def record(r: CalcResult) -> dict:
    return {
        "amount": _s(r.amount),
        "is_minimum": r.is_minimum,
        "articles": r.articles,
        "open_questions": [q.id for q in r.open_questions],
        "steps": [{"articles": list(s.articles), "amount": _s(s.amount)} for s in r.steps],
        "extra": {k: _s(v) if isinstance(v, (Decimal, int, float, type(None))) else v for k, v in r.extra.items()},
    }


def build() -> list[dict]:
    return [{"fn": fn, "args": args, "expected": record(FUNCTIONS[fn](**args))} for fn, args in CASES]


def main() -> None:
    cases = build()
    OUT.write_text(json.dumps(cases, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {len(cases)} cases to {OUT}")


if __name__ == "__main__":
    main()
