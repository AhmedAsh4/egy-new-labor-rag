"""End-of-service amounts under Law 14/2025.

The law has no single end-of-service gratuity. It sets an amount per year of
service for specific ways a contract ends; ``case`` picks which one:

* ``fixed_term_employer``: employer ends a fixed-term contract (art. 154 para. 4)
* ``unlawful_dismissal``: employer ends an open-ended contract without a lawful
  reason (art. 165), or the worker ends it for the employer's serious breach
  (art. 168, treated the same way)
* ``economic``: termination for economic reasons (art. 241 para. 3)
* ``after_sixty``: service after age 60 with no social-insurance rights for it (art. 172)

Pay in lieu of notice (art. 164) and unused leave (art. 125) are separate: see
``notice`` and ``annual_leave``.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from .common import CalcResult, Number, Step, dec, money, oq

Case = Literal["fixed_term_employer", "unlawful_dismissal", "economic", "after_sixty"]

ONE = Decimal(1)
HALF = Decimal("0.5")
ONE_AND_HALF = Decimal("1.5")
FIVE = Decimal(5)
TWO = Decimal(2)


def end_of_service(
    monthly_wage: Number,
    service_years: Number,
    case: Case,
    has_insurance_rights: bool | None = None,
    service_months: Number = 0,
) -> CalcResult:
    """Amount owed to the worker for the given ending of the contract.

    Partial years count pro rata (assumption ``partial-years``): pass 4.5, or
    ``service_years=4, service_months=6``.
    For ``after_sixty``, pass ``service_years`` = years served after age 60 and
    ``has_insurance_rights`` = whether social insurance covers that period.
    """
    wage = dec(monthly_wage, "monthly_wage")
    years = dec(service_years, "service_years") + dec(service_months, "service_months") / 12
    common = oq("wage-basis")
    pro_rata: list[Step] = []
    if years != years.to_integral_value():
        common = [*oq("partial-years"), *common]
        shown = years.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        pro_rata.append(
            Step(
                f"Partial year counted pro rata (assumption): {shown} years of service",
                f"كسر السنة محسوب بنسبته (افتراض): {shown} سنة خدمة",
            )
        )
        years = shown

    if case == "fixed_term_employer":
        amount = wage * ONE * years
        return CalcResult(
            amount=money(amount),
            steps=[
                *pro_rata,
                Step(
                    f"Employer ended a fixed-term contract: one month's wage per year of service = {wage} × {years}",
                    f"إنهاء صاحب العمل لعقد محدد المدة: أجر شهر عن كل سنة خدمة = {wage} × {years}",
                    ("154",),
                    money(amount),
                )
            ],
            open_questions=[*oq("art154-scope"), *common],
        )

    if case == "unlawful_dismissal":
        amount = wage * TWO * years
        return CalcResult(
            amount=money(amount),
            is_minimum=True,
            steps=[
                *pro_rata,
                Step(
                    f"Unlawful dismissal: at least two months' wage per year of service = {wage} × 2 × {years}",
                    f"إنهاء بسبب غير مشروع: تعويض لا يقل عن أجر شهرين عن كل سنة خدمة = {wage} × ٢ × {years}",
                    ("165",),
                    money(amount),
                ),
                Step(
                    "The court sets the actual compensation; this is the floor. Other legal rights are kept.",
                    "المحكمة تحدد التعويض الفعلى، وده الحد الأدنى. ولا يخل ذلك بباقى حقوق العامل.",
                    ("165",),
                ),
            ],
            open_questions=[*oq("art165-minimum"), *common],
        )

    if case == "economic":
        first = min(years, FIVE)
        later = max(years - FIVE, Decimal(0))
        a1 = wage * ONE * first
        a2 = wage * ONE_AND_HALF * later
        return CalcResult(
            amount=money(a1 + a2),
            steps=[
                *pro_rata,
                Step(
                    f"First five years: one month's wage per year = {wage} × {first}",
                    f"أول خمس سنوات: أجر شهر عن كل سنة = {wage} × {first}",
                    ("241",),
                    money(a1),
                ),
                Step(
                    f"Years after the fifth: one and a half months' wage per year = {wage} × 1.5 × {later}",
                    f"ما زاد على خمس سنوات: أجر شهر ونصف عن كل سنة = {wage} × ١٫٥ × {later}",
                    ("241",),
                    money(a2),
                ),
            ],
            open_questions=[*oq("art241-scope"), *common],
        )

    if case == "after_sixty":
        if has_insurance_rights is None:
            raise ValueError("after_sixty needs has_insurance_rights (art. 172)")
        if has_insurance_rights:
            return CalcResult(
                amount=Decimal("0.00"),
                steps=[
                    Step(
                        "Social insurance covers the period after 60, so art. 172 grants no award.",
                        "التأمينات الاجتماعية تغطى المدة بعد الستين، فلا تستحق مكافأة المادة ١٧٢.",
                        ("172",),
                        Decimal("0.00"),
                    )
                ],
                open_questions=oq("art172-insurance"),
            )
        first = min(years, FIVE)
        later = max(years - FIVE, Decimal(0))
        a1 = wage * HALF * first
        a2 = wage * ONE * later
        return CalcResult(
            amount=money(a1 + a2),
            steps=[
                *pro_rata,
                Step(
                    f"First five years after 60: half a month's last wage per year = {wage} × 0.5 × {first}",
                    f"أول خمس سنوات بعد الستين: أجر نصف شهر عن كل سنة = {wage} × ٠٫٥ × {first}",
                    ("172",),
                    money(a1),
                ),
                Step(
                    f"Later years: one month's last wage per year = {wage} × {later}",
                    f"السنوات التالية: أجر شهر عن كل سنة = {wage} × {later}",
                    ("172",),
                    money(a2),
                ),
            ],
            open_questions=[*oq("art172-insurance"), *common],
            notes=["Art. 172 bases the award on the last wage received."],
        )

    raise ValueError(f"Unknown case {case!r}")
