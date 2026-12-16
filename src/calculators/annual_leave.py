"""Annual leave entitlement and the value of unused leave (Law 14/2025, arts. 124-125)."""

from __future__ import annotations

from decimal import Decimal

from .common import CalcResult, Number, Step, dec, money, oq

HALF_YEAR = Decimal("0.5")
TEN = Decimal(10)
FIFTY = Decimal(50)


def annual_leave(
    service_years: Number,
    age: Number,
    days_taken: Number = 0,
    years_all_employers: Number | None = None,
    disability: bool = False,
    hazardous_or_remote: bool = False,
    daily_wage: Number | None = None,
    refused_leave_in_writing: bool = False,
) -> CalcResult:
    """Yearly leave days, days left, and their value when the contract ends.

    ``years_all_employers``: total service with this and earlier employers
    (art. 124 item 3 counts "one employer or more"); defaults to ``service_years``.
    ``disability``: person with a disability or of short stature (item 4).
    ``hazardous_or_remote``: work listed by ministerial decree as hazardous,
    harmful to health or in remote areas (+7 days).
    ``days_taken``: leave already taken this year, casual leave included (art. 128).
    ``daily_wage``: if given, the value of the days left is calculated (art. 125).
    """
    service = dec(service_years, "service_years")
    age_d = dec(age, "age")
    taken = dec(days_taken, "days_taken")
    all_years = dec(years_all_employers, "years_all_employers") if years_all_employers is not None else service
    questions = []
    steps: list[Step] = [
        Step(
            "Leave days do not include public holidays, official occasions or weekly rest days.",
            "لا يدخل فى حساب الإجازة أيام الأعياد والمناسبات الرسمية والراحة الأسبوعية.",
            ("124",),
        )
    ]

    if service < HALF_YEAR:
        steps.append(
            Step(
                "Less than six months of service: no annual leave yet.",
                "مدة الخدمة أقل من ستة أشهر: لا تستحق إجازة سنوية بعد.",
                ("124",),
            )
        )
        return CalcResult(Decimal("0.00"), steps, extra={"entitlement_days": Decimal(0), "remaining_days": Decimal(0)})

    if service < 1:
        steps.append(
            Step(
                "Six to twelve months of service: leave is in proportion to the period served, but the base of the proportion is not settled.",
                "مدة الخدمة من ستة أشهر لأقل من سنة: الإجازة بنسبة المدة، وأساس النسبة غير محسوم.",
                ("124",),
            )
        )
        return CalcResult(None, steps, oq("leave-first-year"), extra={"entitlement_days": None, "remaining_days": None})

    if disability:
        base, why_en, why_ar = Decimal(45), "person with a disability or of short stature", "من الأشخاص ذوى الإعاقة والأقزام"
    elif all_years >= TEN or age_d > FIFTY:
        base, why_en, why_ar = Decimal(30), "ten full years of service or age over fifty", "عشر سنوات خدمة كاملة أو السن فوق خمسين"
        questions += oq("leave-50")
    else:
        base, why_en, why_ar = Decimal(21), "from the second year of service", "اعتبارًا من السنة الثانية"
    questions += oq("leave-year")
    steps.append(Step(f"Yearly leave: {base} days ({why_en})", f"الإجازة السنوية: {base} يوم ({why_ar})", ("124",)))

    entitlement = base
    if hazardous_or_remote:
        entitlement += 7
        steps.append(
            Step(
                "Hazardous, unhealthy or remote work: +7 days",
                "عمل خطر أو مضر بالصحة أو فى منطقة نائية: + ٧ أيام",
                ("124",),
            )
        )

    remaining = max(entitlement - taken, Decimal(0))
    steps.append(
        Step(
            f"Days left this year = {entitlement} − {taken} = {remaining}",
            f"الأيام المتبقية = {entitlement} − {taken} = {remaining}",
            ("124", "128"),
        )
    )
    extra = {"entitlement_days": entitlement, "remaining_days": remaining}
    notes = [
        "At least 15 days must be taken each year, six of them in a row; the balance must be settled at least every three years (art. 125)."
    ]

    if daily_wage is None:
        return CalcResult(None, steps, questions, notes, extra=extra)

    if refused_leave_in_writing:
        steps.append(
            Step(
                "The worker refused the leave in writing, so the right to its pay lapses.",
                "العامل رفض القيام بالإجازة كتابة، فسقط حقه فى مقابلها.",
                ("125",),
                Decimal("0.00"),
            )
        )
        return CalcResult(Decimal("0.00"), steps, questions, notes, extra=extra)

    wage = dec(daily_wage, "daily_wage")
    value = wage * remaining
    steps.append(
        Step(
            f"If the contract ends before the balance is used, its pay is owed: {remaining} × {wage}",
            f"لو انتهت علاقة العمل قبل استنفاد الرصيد يستحق الأجر المقابل له: {remaining} × {wage}",
            ("125",),
            money(value),
        )
    )
    return CalcResult(money(value), steps, [*questions, *oq("daily-wage", "wage-basis")], notes, extra=extra)
