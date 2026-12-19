"""Answer eval: citation accuracy and abstention, running the real agent.

    GROQ_API_KEY=... python -m scripts.eval_answers          # 18 answerable + 8 unanswerable
    GROQ_API_KEY=... python -m scripts.eval_answers --all    # every answerable question

Needs an LLM key (LLM_API_KEY or GROQ_API_KEY); without one it prints why and
exits without writing results. The same chat model judges whether each cited
article supports its claim (src/answer_eval.py). Search uses whatever backend
SEARCH_BACKEND / keys give (keyword-only without Cloudflare keys), and
QUERY_REWRITE applies if set. Results go to eval/results/answers.{json,md}.

Groq's free tier is rate-limited: the run sleeps between questions (--pause).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from src.llm import api_key_from_env  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "eval/questions.json"
RESULTS = ROOT / "eval/results"
SAMPLE_EVERY = 3  # default: every third answerable question


def markdown(summary: dict, backend: str) -> str:
    def pct(x):
        return "-" if x is None else f"{x:.0%}"

    return (
        f"Agent answers ({summary['answerable']} answerable, {summary['unanswerable']} unanswerable questions; search backend: {backend}).\n\n"
        "| Metric | Value |\n|---|---|\n"
        f"| Cited articles that exist | {pct(summary['citation_exists'])} ({summary['citations_checked']} citations) |\n"
        f"| Citations whose article supports the claim (LLM judge) | {pct(summary['citation_supported'])} |\n"
        f"| Answers with every citation supported | {pct(summary['answers_fully_supported'])} |\n"
        f"| Answerable: grounded answer | {pct(summary['answerable_grounded'])} |\n"
        f"| Answerable: cites a gold article | {pct(summary['answerable_gold_cited'])} |\n"
        f"| Answerable: wrongly declined | {pct(summary['false_refusals'])} |\n"
        f"| Unanswerable: declined | {pct(summary['unanswerable_declined'])} (gate: {pct(summary['unanswerable_gate_abstained'])}) |\n"
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--all", action="store_true", help="run every answerable question, not a sample")
    p.add_argument("--pause", type=float, default=2.0, help="seconds between questions (rate limits)")
    p.add_argument("--out", default=RESULTS, type=Path)
    args = p.parse_args()

    if not api_key_from_env():
        print("Skipped: the answer eval runs the real agent and an LLM judge. Set GROQ_API_KEY (or LLM_API_KEY) and rerun.")
        sys.exit(0)

    from src.agent import build_graph, make_tools, run_agent
    from src.answer_eval import llm_judge, score_answer, summarize
    from src.api import MAPPING_FILE, load_mapping
    from src.llm import make_chat_model
    from src.query_rewrite import rewriter_from_env
    from src.rag import LaborRAG

    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    answerable = data["questions"] if args.all else data["questions"][::SAMPLE_EVERY]
    rag = LaborRAG(rewriter=rewriter_from_env())
    model = make_chat_model()
    graph = build_graph(model, make_tools(rag, load_mapping(MAPPING_FILE)))
    judge = llm_judge(model)

    def text(i: str) -> str | None:
        a = rag.get(i)
        return a.content if a else None

    scores, rows = [], []
    items = [(q, q["gold"]) for q in answerable] + [(q, None) for q in data["unanswerable"]]
    for n, (q, gold) in enumerate(items, 1):
        try:
            out = run_agent(graph, q["question"])
        except Exception as e:  # noqa: BLE001 - record and keep going
            print(f"[{n}/{len(items)}] {q['id']} error: {e}")
            rows.append({"id": q["id"], "error": str(e)})
            continue
        s = score_answer(q["id"], out.answer, out.grounded, out.abstained, text, judge, gold)
        scores.append(s)
        rows.append({"id": q["id"], "question": q["question"], "answer": out.answer, **asdict(s)})
        status = "declined" if s.declined else f"cites {s.citations}"
        print(f"[{n}/{len(items)}] {q['id']} {status}")
        time.sleep(args.pause)

    summary = summarize(scores)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "answers.json").write_text(json.dumps({"summary": summary, "backend": rag.backend, "answers": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md = markdown(summary, rag.backend)
    (args.out / "answers.md").write_text(md, encoding="utf-8")
    print()
    print(md)


if __name__ == "__main__":
    main()
