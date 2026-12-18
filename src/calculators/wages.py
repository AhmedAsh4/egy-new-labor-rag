"""Wages owed for days worked but not yet paid (Law 14/2025, arts. 2, 108)."""

from __future__ import annotations

from .common import CalcResult, Number, Step, dec, money, oq


def wages_due(monthly_wage: Number, days: Number) -> CalcResult:
    """Pay for ``days`` worked and not yet paid: daily wage (monthly ÷ 30, art. 2) × days.

    Art. 108: wages and other amounts due are paid in money, at least once a
    month for monthly-paid workers.
    """
    daily = dec(monthly_wage, "monthly_wage") / 30
    n = dec(days, "days")
    value = daily * n
    steps = [
        Step(
            f"Daily wage = monthly wage ÷ 30 = {money(daily)}",
            f"الأجر اليومى = الأجر الشهرى ÷ ٣٠ = {money(daily)}",
            ("2",),
        ),
        Step(
            f"Wages for days worked and not paid = {n} × {money(daily)}",
            f"أجر أيام العمل اللى ما اتصرفتش = {n} × {money(daily)}",
            ("108",),
            money(value),
        ),
    ]
    return CalcResult(money(value), steps, oq("daily-wage", "wage-basis"))
