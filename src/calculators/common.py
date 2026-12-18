"""Shared types for the Law 14/2025 calculators.

Every rule a calculator applies cites its article. Where the law's text is
unclear or silent, the calculator applies a stated assumption and attaches it
from ``OPEN_QUESTIONS`` with ``kind="assumption"``; the result shows it so a
reader knows the figure rests on it. Readings of the text that should be
checked by hand are in the same register with ``kind="check"``.

This is a portfolio demo, not legal advice: the assumptions are reasonable
readings, not settled law.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

Number = int | float | str | Decimal

LAW = "14/2025"


def dec(x: Number, name: str = "value") -> Decimal:
    """Convert to Decimal via str so floats like 0.1 stay exact; reject negatives."""
    d = x if isinstance(x, Decimal) else Decimal(str(x))
    if not d.is_finite() or d < 0:
        raise ValueError(f"{name} must be a non-negative number, got {x!r}")
    return d


def money(d: Decimal) -> Decimal:
    """Round to piastres for display. Rounding is an implementation choice, not a rule from the law."""
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class OpenQuestion:
    id: str
    kind: Literal["assumption", "check"]  # assumption: the law is silent, we chose a rule; check: a reading to verify
    articles: tuple[str, ...]
    question: str


@dataclass(frozen=True)
class Step:
    en: str
    ar: str
    articles: tuple[str, ...] = ()
    amount: Decimal | None = None


@dataclass
class CalcResult:
    amount: Decimal | None  # EGP; None when an open question blocks the figure
    steps: list[Step]
    open_questions: list[OpenQuestion] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    is_minimum: bool = False  # True where the law sets a floor ("لا يقل عن")
    extra: dict = field(default_factory=dict)

    @property
    def articles(self) -> list[str]:
        seen: list[str] = []
        for s in self.steps:
            for a in s.articles:
                if a not in seen:
                    seen.append(a)
        return sorted(seen, key=_article_key)


def _article_key(a: str) -> tuple[int, int]:
    if a.startswith("issuance-"):
        return (0, int(a.split("-")[1]))
    return (1, int(a))


Q = OpenQuestion

OPEN_QUESTIONS: dict[str, OpenQuestion] = {
    q.id: q
    for q in [
        Q(
            "wage-basis",
            "check",
            ("1",),
            "Which wage counts as 'أجر' for notice pay, compensation and leave pay: the basic wage only or the full "
            "wage with variable elements (art. 1 item 4)? The calculators use whatever wage the caller passes.",
        ),
        Q(
            "daily-wage",
            "check",
            ("2",),
            "Daily wage = monthly wage ÷ 30, from art. 2 ('the month is thirty days unless agreed otherwise'). "
            "Art. 109 gives a different method for production and commission workers. Confirm art. 2 supports this "
            "division for leave and rest-day pay.",
        ),
        Q(
            "hourly-wage",
            "assumption",
            ("2", "117", "121"),
            "ASSUMPTION: hourly wage = monthly wage ÷ 30 ÷ 8. Art. 121 bases overtime on 'أجر ساعة عمله الأصلية' "
            "but no article converts a monthly wage into an hourly one; we use the 30-day month (art. 2) and the "
            "8-hour maximum working day (art. 117). An hourly wage passed in directly is used as is.",
        ),
        Q(
            "partial-years",
            "assumption",
            ("154", "165", "172", "241"),
            "ASSUMPTION: a partial year of service counts pro rata (e.g. 4 years 6 months = 4.5 years) for 'per "
            "year of service' payments. The law does not say whether partial years count pro rata, are dropped or "
            "are rounded.",
        ),
        Q(
            "art154-scope",
            "check",
            ("154",),
            "Art. 154 para. 4 (one month per year when the employer ends the contract) follows paragraphs about "
            "fixed-term contracts longer than five years. Does it apply to every fixed-term contract the employer "
            "ends, or only to those longer than five years? Implemented as stated, without the five-year condition.",
        ),
        Q(
            "art165-minimum",
            "check",
            ("165", "168"),
            "Art. 165 sets compensation for unlawful dismissal at 'not less than' two months per year; the court "
            "sets the actual amount. The result is reported as a minimum. Art. 168 treats a worker's termination "
            "for the employer's serious breach the same way.",
        ),
        Q(
            "art241-scope",
            "check",
            ("236", "241"),
            "Art. 241 para. 3 ('في جميع الأحوال') grants one month per year for the first five years and 1.5 months "
            "per later year. Confirm it covers every termination for economic reasons and not only a worker who "
            "leaves after the employer changes the contract terms.",
        ),
        Q(
            "art172-insurance",
            "check",
            ("172",),
            "Art. 172 grants the after-60 award only for periods with no rights under the social insurance "
            "old-age, disability and death scheme. The caller must say whether such rights exist.",
        ),
        Q(
            "leave-first-year",
            "assumption",
            ("124",),
            "ASSUMPTION: for 6 to 12 months of service, leave = 15 days × months served ÷ 12. Art. 124 gives 15 days "
            "'in the first year' and, for service under one year, leave 'in proportion to the period served' after "
            "at least six months, without saying what the proportion is taken of; we take it of the 15 days.",
        ),
        Q(
            "leave-year",
            "check",
            ("124",),
            "'From the second year' (21 days) is read as: service of one full year or more. The law does not say "
            "whether the leave year follows the calendar or the service anniversary.",
        ),
        Q(
            "leave-50",
            "check",
            ("124",),
            "30 days for a worker 'whose age exceeded fifty' is read as age > 50 at the time of the calculation, "
            "regardless of length of service (once service is a full year or more).",
        ),
        Q(
            "rest-day-pay",
            "check",
            ("120", "121"),
            "Work on the weekly rest day: art. 121 grants 'مثل أجره' as compensation for the day plus a substitute "
            "day. Read as one extra day's wage on top of the rest day's normal pay (art. 120 makes the weekly rest "
            "paid). Confirm.",
        ),
        Q(
            "worker-short-notice",
            "assumption",
            ("161", "164"),
            "ASSUMPTION (low confidence): a worker who leaves without serving the notice may owe the employer an "
            "amount equal to their wage for the unserved part, mirroring the employer's duty in art. 164 and the "
            "general civil-law rule for open-ended contracts, unless the employer waived the notice (art. 161 para. "
            "2). Art. 164 itself only says the contract ends when the worker leaves; sources disagree on what the "
            "worker owes, and a court may require proof of actual damage.",
        ),
        Q(
            "notice-partial",
            "check",
            ("156", "164"),
            "Pay in lieu of the unserved part of the notice is calculated as monthly wage × unserved months "
            "(art. 164 'أجره عن مدة المهلة أو الجزء الباقي منها'). Days can be passed as fractions of a month.",
        ),
    ]
}


def oq(*ids: str) -> list[OpenQuestion]:
    return [OPEN_QUESTIONS[i] for i in ids]
