"""Tools the agent can call: law search, the four calculators and the old/new comparison.

Every tool returns JSON. Results that rest on articles list them under
``article_ids``; the graph collects those ids as the evidence an answer may cite.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Literal

from langchain_core.tools import StructuredTool

from src.calculators import CalcResult, annual_leave, end_of_service, notice, overtime
from src.corpus import LAW_ID, OLD_LAW_ID
from src.mapping import Mapping, diff_segments
from src.rag import LaborRAG

MAX_TEXT_CHARS = 1500


def _dump(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, default=lambda o: str(o) if isinstance(o, Decimal) else o)


def calc_payload(r: CalcResult) -> dict:
    return {
        "amount_egp": None if r.amount is None else str(r.amount),
        "is_minimum": r.is_minimum,
        "steps": [{"en": s.en, "ar": s.ar, "articles": list(s.articles)} for s in r.steps],
        "article_ids": r.articles,
        "open_questions": [{"id": q.id, "kind": q.kind, "articles": list(q.articles), "question": q.question} for q in r.open_questions],
        "notes": r.notes,
        "extra": {k: (None if v is None else str(v)) for k, v in r.extra.items()},
    }


def make_tools(rag: LaborRAG, mapping: Mapping | None = None) -> list[StructuredTool]:
    def search_law(query: str, law: Literal["14/2025", "12/2003"] = LAW_ID, k: int = 5) -> str:
        """Search the text of Labour Law 14/2025 (default) or the old Law 12/2003 and return the most relevant articles. Write the query in formal Arabic legal terms (e.g. "الإجازة السنوية", "مهلة الإخطار", "الأجر الإضافي"), not dialect or English: the search may be keyword-based."""
        if law not in rag.laws:
            return _dump({"error": f"Law {law} is not loaded yet.", "article_ids": []})
        hits, signals = rag.retrieve_with_signals(query, k=max(1, min(k, 8)), law=law)
        if signals.abstain:
            # Too weak a match to build an answer on (src/abstain.py): no evidence to cite.
            return _dump(
                {
                    "results": [],
                    "article_ids": [],
                    "abstained": True,
                    "confidence": round(signals.keyword, 3),
                    "message": "No article of this law matches the search closely enough. Try other formal Arabic terms, or tell the user the law does not seem to cover this.",
                }
            )
        return _dump(
            {
                "confidence": round(signals.keyword, 3),
                "results": [
                    {
                        "id": h.article.id,
                        "law": h.article.law,
                        "label_en": h.article.label_en,
                        "label_ar": h.article.label_ar,
                        "sections": h.article.sections,
                        "text": h.article.content[:MAX_TEXT_CHARS],
                        "score": round(h.score, 3),
                    }
                    for h in hits
                ],
                "article_ids": [h.article.id for h in hits],
            }
        )

    def _calc(fn, **kwargs) -> str:
        try:
            return _dump(calc_payload(fn(**kwargs)))
        except ValueError as e:
            return _dump({"error": str(e), "article_ids": []})

    def end_of_service_pay(
        monthly_wage: float,
        service_years: float,
        case: Literal["fixed_term_employer", "unlawful_dismissal", "economic", "after_sixty"],
        has_insurance_rights: bool | None = None,
        service_months: float = 0,
    ) -> str:
        """Amount owed per year of service when a contract ends: fixed_term_employer (art. 154), unlawful_dismissal (art. 165/168, a minimum), economic (art. 241), after_sixty (art. 172; needs has_insurance_rights). Partial years count pro rata (an assumption)."""
        return _calc(
            end_of_service,
            monthly_wage=monthly_wage,
            service_years=service_years,
            case=case,
            has_insurance_rights=has_insurance_rights,
            service_months=service_months,
        )

    def notice_pay(
        monthly_wage: float,
        ended_by: Literal["employer", "worker"],
        notice_served_months: float = 0,
        agreed_notice_months: float = 3,
        employer_waived: bool = False,
    ) -> str:
        """Notice period (3 months, art. 156) and the pay in lieu owed when an open-ended contract is ended (art. 164). If the worker left early, extra.owed_by_worker is what they may owe the employer (an assumption)."""
        return _calc(
            notice,
            monthly_wage=monthly_wage,
            ended_by=ended_by,
            notice_served_months=notice_served_months,
            agreed_notice_months=agreed_notice_months,
            employer_waived=employer_waived,
        )

    def annual_leave_days(
        service_years: float,
        age: float,
        days_taken: float = 0,
        years_all_employers: float | None = None,
        disability: bool = False,
        hazardous_or_remote: bool = False,
        daily_wage: float | None = None,
        refused_leave_in_writing: bool = False,
    ) -> str:
        """Yearly leave entitlement, days left and, given daily_wage, the pay owed for unused days when the contract ends (arts. 124, 125, 128)."""
        return _calc(
            annual_leave,
            service_years=service_years,
            age=age,
            days_taken=days_taken,
            years_all_employers=years_all_employers,
            disability=disability,
            hazardous_or_remote=hazardous_or_remote,
            daily_wage=daily_wage,
            refused_leave_in_writing=refused_leave_in_writing,
        )

    def overtime_pay(
        hourly_wage: float | None = None,
        day_hours: float = 0,
        night_hours: float = 0,
        rest_days_worked: float = 0,
        holiday_days_worked: float = 0,
        daily_wage: float | None = None,
        monthly_wage: float | None = None,
    ) -> str:
        """Minimum overtime pay (+35% day, +70% night, art. 121) and extra pay for rest days (art. 121) and holidays (art. 129). Give hourly_wage, or monthly_wage to derive it as monthly / 30 / 8 (an assumption)."""
        return _calc(
            overtime,
            hourly_wage=hourly_wage,
            monthly_wage=monthly_wage,
            day_hours=day_hours,
            night_hours=night_hours,
            rest_days_worked=rest_days_worked,
            holiday_days_worked=holiday_days_worked,
            daily_wage=daily_wage,
        )

    def compare_old_new(new_article: int) -> str:
        """Compare an article of Law 14/2025 with its counterpart in Law 12/2003: the match, both texts and the words removed and added."""
        if mapping is None:
            return _dump({"error": "The old/new article mapping has not been built yet.", "article_ids": []})
        new_id = str(new_article)
        pair = mapping.by_new(new_id)
        new = rag.get(new_id)
        if pair is None or new is None:
            return _dump({"error": f"No mapping for article {new_article}.", "article_ids": []})
        old = rag.get(pair.old_id) if pair.old_id else None
        ids = [new_id] + ([old.id] if old else [])
        return _dump(
            {
                "new": {"id": new.id, "label_en": new.label_en, "text": new.content[:MAX_TEXT_CHARS]},
                "old": {"id": old.id, "label_en": old.label_en, "text": old.content[:MAX_TEXT_CHARS]} if old else None,
                "relation": pair.relation,  # same / amended / new / unverified / unpaired (no old article close enough)
                "verified": pair.method.endswith("+llm"),
                "checked_by_hand": pair.checked_by_hand,
                "summary_en": pair.summary_en,
                "summary_ar": pair.summary_ar,
                "diff": diff_segments(old.content, new.content) if old else None,
                "article_ids": ids,
            }
        )

    tools = [search_law, end_of_service_pay, notice_pay, annual_leave_days, overtime_pay, compare_old_new]
    return [StructuredTool.from_function(f) for f in tools]


__all__ = ["make_tools", "calc_payload", "OLD_LAW_ID"]
