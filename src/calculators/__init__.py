"""Calculation tools for Labour Law No. 14 of 2025.

Each function returns a ``CalcResult`` with the amount (EGP, or ``None`` when an
open question blocks it), the step-by-step working with the articles each step
relies on, and the open questions that apply. Run
``python -m src.calculators`` to list every open question.
"""

from .annual_leave import annual_leave, leave_pay
from .common import OPEN_QUESTIONS, CalcResult, OpenQuestion, Step
from .end_of_service import end_of_service
from .notice import notice
from .overtime import overtime
from .wages import wages_due

__all__ = [
    "OPEN_QUESTIONS",
    "CalcResult",
    "OpenQuestion",
    "Step",
    "annual_leave",
    "daily_wage_from_monthly",
    "end_of_service",
    "leave_pay",
    "notice",
    "overtime",
    "wages_due",
]


def daily_wage_from_monthly(monthly_wage):
    """Monthly wage ÷ 30, using art. 2 ("the month is thirty days unless agreed otherwise").

    Kept separate from the calculators because it is an interpretation to check
    (open question ``daily-wage``); art. 109 sets another method for production
    and commission workers.
    """
    from .common import dec

    return dec(monthly_wage, "monthly_wage") / 30
