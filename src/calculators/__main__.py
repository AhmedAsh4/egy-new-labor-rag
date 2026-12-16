"""Print the calculators' open questions: python -m src.calculators"""

from .common import OPEN_QUESTIONS

for kind, title in (("todo", "Not calculated (TODO)"), ("check", "Implemented, needs checking")):
    print(f"## {title}\n")
    for q in OPEN_QUESTIONS.values():
        if q.kind == kind:
            arts = ", ".join(q.articles)
            print(f"- `{q.id}` (art. {arts}): {q.question}")
    print()
