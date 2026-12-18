"""Print the calculators' assumptions and readings to check: python -m src.calculators"""

from .common import OPEN_QUESTIONS

for kind, title in (("assumption", "Assumptions (the law is silent; a rule was chosen)"), ("check", "Readings to check")):
    print(f"## {title}\n")
    for q in OPEN_QUESTIONS.values():
        if q.kind == kind:
            arts = ", ".join(q.articles)
            print(f"- `{q.id}` (art. {arts}): {q.question}")
    print()
