"""Overtime, rest-day and public-holiday work pay (Law 14/2025, arts. 121, 129)."""

from __future__ import annotations

from decimal import Decimal

from .common import CalcResult, Number, Step, dec, money, oq

DAY_RATE = Decimal("1.35")  # wage + 35% (art. 121)
NIGHT_RATE = Decimal("1.70")  # wage + 70% (art. 121)
REST_DAY_EXTRA = Decimal(1)  # "مثل أجره" (art. 121), see open question rest-day-pay
HOLIDAY_EXTRA = Decimal(2)  # "مثلى هذا الأجر" (art. 129)


def overtime(
    hourly_wage: Number | None = None,
    day_hours: Number = 0,
    night_hours: Number = 0,
    rest_days_worked: Number = 0,
    holiday_days_worked: Number = 0,
    daily_wage: Number | None = None,
    monthly_wage: Number | None = None,
) -> CalcResult:
    """Minimum extra pay for overtime hours and for work on rest days and holidays.

    Give ``hourly_wage``, or ``monthly_wage`` to derive it as monthly ÷ 30 ÷ 8
    (assumption ``hourly-wage``). ``daily_wage`` (or ``monthly_wage`` ÷ 30) is
    needed only for rest-day and holiday work. Night means sunset to sunrise
    (art. 1 item 12). The amounts are minimums: a contract may set more (art. 121).
    """
    steps: list[Step] = []
    questions = oq("wage-basis")
    monthly = dec(monthly_wage, "monthly_wage") if monthly_wage is not None else None
    if hourly_wage is not None:
        hourly = dec(hourly_wage, "hourly_wage")
    elif monthly is not None:
        hourly = monthly / 30 / 8
        questions = [*oq("hourly-wage"), *questions]
        steps.append(
            Step(
                f"Hourly wage (assumption) = monthly wage ÷ 30 days ÷ 8 hours = {monthly} ÷ 30 ÷ 8 = {money(hourly)}",
                f"أجر الساعة (افتراض) = الأجر الشهرى ÷ ٣٠ يوم ÷ ٨ ساعات = {monthly} ÷ ٣٠ ÷ ٨ = {money(hourly)}",
                ("2", "117"),
            )
        )
    else:
        raise ValueError("give hourly_wage or monthly_wage")
    if daily_wage is None and monthly is not None:
        daily_wage = monthly / 30
    day_h = dec(day_hours, "day_hours")
    night_h = dec(night_hours, "night_hours")
    rest_d = dec(rest_days_worked, "rest_days_worked")
    hol_d = dec(holiday_days_worked, "holiday_days_worked")
    if (rest_d or hol_d) and daily_wage is None:
        raise ValueError("daily_wage is needed for rest-day or holiday work")

    total = Decimal(0)

    if day_h:
        a = day_h * hourly * DAY_RATE
        total += a
        steps.append(
            Step(
                f"Daytime overtime: at least the hourly wage + 35% = {day_h} × {hourly} × 1.35",
                f"ساعات إضافية نهارية: لا تقل عن أجر الساعة + ٣٥٪ = {day_h} × {hourly} × ١٫٣٥",
                ("121",),
                money(a),
            )
        )
    if night_h:
        a = night_h * hourly * NIGHT_RATE
        total += a
        steps.append(
            Step(
                f"Night overtime (sunset to sunrise): at least the hourly wage + 70% = {night_h} × {hourly} × 1.70",
                f"ساعات إضافية ليلية (من الغروب للشروق): لا تقل عن أجر الساعة + ٧٠٪ = {night_h} × {hourly} × ١٫٧",
                ("1", "121"),
                money(a),
            )
        )
    if rest_d:
        daily = dec(daily_wage, "daily_wage")
        a = rest_d * daily * REST_DAY_EXTRA
        total += a
        steps.append(
            Step(
                f"Work on the weekly rest day: one extra day's wage per day, plus a substitute day off the next week = {rest_d} × {daily}",
                f"العمل فى يوم الراحة الأسبوعية: مثل الأجر تعويضًا عن كل يوم، ويوم آخر عوضًا عنه خلال الأسبوع التالى = {rest_d} × {daily}",
                ("120", "121"),
                money(a),
            )
        )
        questions = [*questions, *oq("rest-day-pay")]
    if hol_d:
        daily = dec(daily_wage, "daily_wage")
        a = hol_d * daily * HOLIDAY_EXTRA
        total += a
        steps.append(
            Step(
                f"Work on a public holiday: twice the day's wage on top of it = {hol_d} × {daily} × 2 "
                "(or a substitute day, if the worker asks in writing)",
                f"العمل فى العطلات والأعياد: مثلا أجر اليوم بالإضافة لأجره = {hol_d} × {daily} × ٢ "
                "(أو يوم آخر عوضًا عنه بطلب كتابى من العامل)",
                ("129",),
                money(a),
            )
        )
    if daily_wage is not None:
        questions = [*questions, *oq("daily-wage")]

    notes = [
        "Overtime beyond arts. 117-120 is allowed only for unusual work needs or exceptional circumstances, "
        "reported to the labour office within seven days; time at the workplace may not exceed 12 hours a day (art. 121).",
    ]
    return CalcResult(money(total), steps, questions, notes, is_minimum=True)
