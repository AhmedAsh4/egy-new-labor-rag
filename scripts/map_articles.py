"""Build the Law 14/2025 → Law 12/2003 article mapping (data/files/article_map.json).

Needs both laws' chunks and the shared index (scripts/build_chunks.py,
scripts/build_index.py). With an LLM key the model checks only the unsure pairs
(about 130 articles, sent 2 per request); with --no-llm, pairs below the
similarity cutoff are left unpaired and the rest kept as "unverified".

    python -m scripts.map_articles            # bge-m3 similarity + LLM check
    python -m scripts.map_articles --no-llm   # similarity only

Requests are batched (--batch) and spaced out (--pace) to fit a free tier.
Groq's free tier gives each model its own limits (gpt-oss-120b and gpt-oss-20b:
10 requests and 8K tokens a minute, 100 requests and 200K tokens a day). A
per-minute 429 is waited out; when the main model reaches a daily limit, the
fallback model (--fallback-model) takes over. Answers are requested as strict
JSON (a schema listing the allowed candidate ids); a reply that still can't be
used is retried alone once, then logged to <out>.llm_failures.jsonl.
Each pair records the model
that checked it. If both run out, the run writes the mapping with what it has
and keeps every answer in a cache file next to it; run it again to finish.
"""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from dotenv import load_dotenv

from src.corpus import OLD_LAW_ID
from src.llm import LLMNotConfigured, LLMSettings, make_chat_model
from src.mapping import K_CANDIDATES, MIN_SIMILARITY, ModelChain, PacedJudge, build_mapping
from src.rag import LaborRAG

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/files/article_map.json"


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=OUT, type=Path)
    p.add_argument("--k", default=K_CANDIDATES, type=int, help="old-law candidates per article")
    p.add_argument("--no-llm", action="store_true")
    p.add_argument("--min-similarity", default=MIN_SIMILARITY, type=float, help="leave unchecked pairs below this cosine score unpaired")
    p.add_argument("--pace", default=25.0, type=float, help="seconds between LLM calls (0 for paid tiers)")
    p.add_argument("--batch", default=2, type=int, help="articles checked per LLM request")
    p.add_argument("--model", help="override LLM_MODEL for this run")
    p.add_argument("--fallback-model", default="openai/gpt-oss-20b", help="used when the main model reaches a limit ('' for none)")
    p.add_argument("--cache", type=Path, help="LLM answers kept between runs (default: <out>.llm_cache.json)")
    args = p.parse_args()
    cache_path = args.cache or args.out.with_suffix(".llm_cache.json")

    rag = LaborRAG()
    if OLD_LAW_ID not in rag.laws:
        sys.exit("Law 12/2003 chunks are missing: see data/files/old_law/README.md")
    if rag.index is None:
        sys.exit("No index: run python -m scripts.build_index first")
    llm = None
    if not args.no_llm:
        try:
            base = LLMSettings.from_env()
            names = [args.model or base.model]
            if args.fallback_model and args.fallback_model not in names:
                names.append(args.fallback_model)
            judges = []
            for name in names:
                settings = replace(base, model=name)
                if "gpt-oss" in name:
                    settings = replace(settings, reasoning_effort="low")  # fewer tokens; the task is a lookup
                judges.append(PacedJudge(make_chat_model(settings), pace=args.pace))
            llm = ModelChain(judges, names)
            print(f"Checking with {' then '.join(names)}")
        except LLMNotConfigured as e:
            sys.exit(f"{e} Or pass --no-llm.")
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if llm and cache_path.exists() else {}
    if cache:
        print(f"Reusing {len(cache)} LLM answers from {cache_path}")

    def save(key: str, text: str) -> None:
        cache[key] = text
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  checked {key.split('|')[0]} ({len(cache)} answers saved)", flush=True)

    failures_path = args.out.with_suffix(".llm_failures.jsonl")
    failures_path.unlink(missing_ok=True)
    failed: set[str] = set()

    def log_failure(ids: list[str], text: str) -> None:
        failed.update(ids)
        with failures_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"articles": ids, "reply": text}, ensure_ascii=False) + "\n")
        print(f"  no usable answer for {', '.join(ids)} (reply kept in {failures_path.name})", flush=True)

    mapping = build_mapping(
        rag.articles, rag.index, llm, k=args.k, min_similarity=args.min_similarity, cache=cache,
        on_reply=save, batch_size=args.batch, structured=True, on_failure=log_failure,
    )
    args.out.write_text(mapping.to_json() + "\n", encoding="utf-8")
    counts = {}
    for pair in mapping.pairs:
        counts[pair.relation] = counts.get(pair.relation, 0) + 1
    print(f"Wrote {len(mapping.pairs)} pairs {counts}, {len(mapping.removed_old)} old articles unmatched -> {args.out}")
    if llm is not None:
        pending = mapping.meta["llm_pending"]
        done = mapping.meta["llm_checks"] - pending
        unanswered = mapping.meta["llm_unanswered"]
        print(f"LLM checks: {done - unanswered} answered, {unanswered} without a usable answer, {pending} left.")
        if unanswered:
            print(f"Their replies are in {failures_path}. Running again asks only those.")
        if pending:
            print("Every model reached its daily limit. Run the same command again tomorrow to check the rest.")


if __name__ == "__main__":
    main()
