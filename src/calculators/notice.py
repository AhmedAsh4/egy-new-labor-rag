"""Notice period and pay in lieu of notice for open-ended contracts (Law 14/2025)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from .common import CalcResult, Number, Step, dec, money, oq

STATUTORY_NOTICE_MONTHS = Decimal(3)  # art. 156


def notice(
    monthly_wage: Number,
    ended_by: Literal["employer", "worker"],
    notice_served_months: Number = 0,
    agreed_notice_months: Number = STATUTORY_NOTICE_MONTHS,
    employer_waived: bool = False,
) -> CalcResult:
    """Notice owed when an open-ended contract is ended.

    ``notice_served_months``: how much of the notice ran before the contract
    ended (0 if none was given). ``agreed_notice_months``: a longer notice agreed
    in the contract (art. 161 allows longer, never shorter).
    ``employer_waived``: the employer let the worker off the notice (art. 161 para. 2).

    ``amount`` is what the employer owes the worker. When the worker leaves
    early, what the worker may owe the employer is in ``extra["owed_by_worker"]``
    (assumption ``worker-short-notice``).
    """
    wage = dec(monthly_wage, "monthly_wage")
    served = dec(notice_served_months, "notice_served_months")
    period = dec(agreed_notice_months, "agreed_notice_months")
    if period < STATUTORY_NOTICE_MONTHS:
        raise ValueError("Notice cannot be agreed below three months (art. 161)")

    steps = [
        Step(
            f"Notice for an open-ended contract: {period} months, in writing",
            f"مهلة الإخطار فى العقد غير محدد المدة: {period} أشهر، كتابة",
            ("156", "161") if period > STATUTORY_NOTICE_MONTHS else ("156",),
        )
    ]
    unserved = max(period - served, Decimal(0))
    extra = {"notice_months": period, "unserved_months": unserved}

    if ended_by == "employer":
        amount = wage * unserved
        steps.append(
            Step(
                f"Employer ended the contract with {unserved} months of notice unserved: wage for that part = {wage} × {unserved}",
                f"صاحب العمل أنهى العقد قبل انقضاء المهلة بـ {unserved} شهر: أجر الجزء الباقى = {wage} × {unserved}",
                ("164",),
                money(amount),
            )
        )
        notes = []
        if unserved:
            notes.append("The unserved notice counts as service, and the employer keeps its obligations for it (art. 164 para. 2).")
        return CalcResult(money(amount), steps, oq("notice-partial", "wage-basis"), notes, extra=extra)

    if ended_by == "worker":
        steps.append(
            Step(
                "Worker ended the contract: no pay in lieu of notice is owed to the worker. If they left early, the contract ends when they stop work.",
                "العامل هو اللى أنهى العقد: لا يستحق بدل مهلة إخطار، ولو ترك العمل قبل انقضاء المهلة ينتهى العقد من وقت تركه العمل.",
                ("164",),
                Decimal("0.00"),
            )
        )
        notes = ["The employer may waive all or part of the worker's notice (art. 161 para. 2)."]
        open_q = []
        owed = Decimal("0.00")
        if unserved and employer_waived:
            steps.append(
                Step(
                    "The employer waived the notice, so the worker owes nothing for leaving early.",
                    "صاحب العمل أعفى العامل من مهلة الإخطار، فلا يلتزم العامل بشيء عن تركه العمل مبكرًا.",
                    ("161",),
                    Decimal("0.00"),
                )
            )
        elif unserved:
            owed = money(wage * unserved)
            open_q = oq("worker-short-notice", "wage-basis")
            steps.append(
                Step(
                    f"Assumption: the worker may owe the employer their wage for the unserved notice = {wage} × {unserved} = {owed}",
                    f"افتراض: قد يلتزم العامل لصاحب العمل بأجره عن الجزء الباقى من المهلة = {wage} × {unserved} = {owed}",
                    ("161", "164"),
                    owed,
                )
            )
        extra["owed_by_worker"] = owed
        return CalcResult(Decimal("0.00"), steps, open_q, notes, extra=extra)

    raise ValueError(f"ended_by must be 'employer' or 'worker', got {ended_by!r}")
