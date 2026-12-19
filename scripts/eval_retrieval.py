"""Retrieval eval: recall@5, recall@10 and MRR for keyword, dense and hybrid search.

    python -m scripts.eval_retrieval              # writes eval/results/retrieval.{json,md}

Questions and gold article ids are in eval/questions.json (Law 14/2025 only;
the labels are a draft to be reviewed). Each system runs only when what it
needs is present, and the report says why a row was skipped:

* bm25                 always (no model, no key)
* bm25+rewrite         LLM key set (LLM_API_KEY or GROQ_API_KEY): dialect/English
                       questions are rewritten into formal Arabic first
* dense-e5, hybrid-e5  frontend/public/search-dense.json (or DENSE_FILE) and a query model:
                       the ONNX export in E5_MODEL_DIR (as the retrieval service), else
                       sentence-transformers
                       (pip install -r requirements-embed.txt); the browser's setup
* dense-bge-m3, hybrid-bge-m3
                       data/files/index.npz and Cloudflare keys; the agent's setup

Metrics, per question then averaged: recall@k = share of the gold articles in
the top k; MRR = 1 / rank of the first gold article in the top 10 (0 if none).
The abstention section reports the confidence signal of src/abstain.py on the
answerable questions and on the unanswerable ones.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from scripts.build_index import existing, load_all
from src.llm import api_key_from_env
from src.abstain import confidence, tune_threshold
from src.hybrid import DEPTH, DenseIndex, fuse
from src.lexical import LexicalIndex
from src.rag import DEFAULT_CHUNKS, DEFAULT_INDEX

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "eval/questions.json"
RESULTS = ROOT / "eval/results"
DENSE_FILE = Path(os.environ.get("DENSE_FILE") or ROOT / "frontend/public/search-dense.json")
LAW = "14/2025"
KS = (5, 10)

Search = Callable[[str], list[str]]  # question -> ranked article ids (top 10+)


@dataclass
class System:
    name: str
    search: Search | None
    skipped: str = ""
    notes: list[str] = field(default_factory=list)


def score(ranked: list[str], gold: list[str]) -> dict[str, float]:
    out = {f"recall@{k}": sum(g in ranked[:k] for g in gold) / len(gold) for k in KS}
    rank = next((i + 1 for i, r in enumerate(ranked[:10]) if r in gold), None)
    out["mrr"] = 1 / rank if rank else 0.0
    return out


def mean(rows: list[dict[str, float]]) -> dict[str, float]:
    return {m: sum(r[m] for r in rows) / len(rows) for m in rows[0]} if rows else {}


def evaluate(system: System, questions: list[dict]) -> dict:
    rows, per_q = [], []
    t0 = time.perf_counter()
    for q in questions:
        ranked = system.search(q["question"])
        s = score(ranked, q["gold"])
        rows.append((q["lang"], s))
        per_q.append({"id": q["id"], "top5": ranked[:5], **{k: round(v, 4) for k, v in s.items()}})
    by_lang = {lang: mean([s for l, s in rows if l == lang]) for lang in sorted({l for l, _ in rows})}
    return {
        "overall": mean([s for _, s in rows]),
        "by_lang": by_lang,
        "seconds": round(time.perf_counter() - t0, 2),
        "questions": per_q,
    }


def _bm25(lexical: LexicalIndex, rewrite: Callable[[str], str] | None = None) -> Search:
    def run(q: str) -> list[str]:
        if rewrite is not None:
            r = rewrite(q)
            q = q if r == q else f"{r} {q}"
        return [h.id for h in lexical.search(q, DEPTH, law=LAW)]

    return run


def _hybrid(bm25: Search, dense: Search, order: dict[str, int]) -> Search:
    return lambda q: [i for i, _ in fuse(bm25(q), dense(q), DEPTH, order=order)]


def _e5_query_embedder(meta: dict):
    """A query -> vector function, or the reason there is none."""
    prefix = meta.get("query_prefix", "query: ")
    if os.environ.get("E5_MODEL_DIR"):
        from src.onnx_embedder import OnnxE5Embedder

        model = OnnxE5Embedder(os.environ["E5_MODEL_DIR"], prefix=prefix)
        return lambda q: model.embed([q])[0]
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return "no query model (set E5_MODEL_DIR, or pip install -r requirements-embed.txt)"
    st = SentenceTransformer(meta["model"])
    return lambda q: st.encode([prefix + q], normalize_embeddings=True)[0]


def build_systems(lexical: LexicalIndex) -> list[System]:
    systems = [System("bm25", _bm25(lexical))]
    order = lexical.position

    from src.query_rewrite import QueryRewriter

    if api_key_from_env():
        from src.llm import make_chat_model

        rw = QueryRewriter(make_chat_model())
        systems.append(System("bm25+rewrite", _bm25(lexical, rw), notes=["only dialect/English questions are rewritten"]))
    else:
        systems.append(System("bm25+rewrite", None, "no LLM key (set GROQ_API_KEY)"))

    # browser setup: e5-small vectors + local query embedding
    if not DENSE_FILE.exists():
        reason = "no frontend/public/search-dense.json (run python -m scripts.build_dense_index)"
        systems += [System("dense-e5", None, reason), System("hybrid-e5", None, reason)]
    else:
        dense = DenseIndex.load(DENSE_FILE)
        embed_query = _e5_query_embedder(dense.meta)
        if isinstance(embed_query, str):
            systems += [System("dense-e5", None, embed_query), System("hybrid-e5", None, embed_query)]
        else:
            cache: dict[str, list[str]] = {}

            def e5(q: str) -> list[str]:
                if q not in cache:
                    cache[q] = [h.id for h in dense.search(embed_query(q), DEPTH, law=LAW)]
                return cache[q]

            systems += [System("dense-e5", e5), System("hybrid-e5", _hybrid(systems[0].search, e5, order))]

    # agent setup: bge-m3 vectors + Cloudflare query embedding
    if not (os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN")) or not DEFAULT_INDEX.exists():
        reason = "no Cloudflare keys (CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN)" if DEFAULT_INDEX.exists() else "no data/files/index.npz"
        systems += [System("dense-bge-m3", None, reason), System("hybrid-bge-m3", None, reason)]
    else:
        from src.embeddings import CloudflareEmbedder
        from src.vector_index import VectorIndex

        index = VectorIndex.load(ROOT / DEFAULT_INDEX)
        emb = CloudflareEmbedder()
        cache2: dict[str, list[str]] = {}

        def bge(q: str) -> list[str]:
            if q not in cache2:
                cache2[q] = [h.id for h in index.search(emb.embed([q])[0], DEPTH, law=LAW)]
            return cache2[q]

        systems += [System("dense-bge-m3", bge), System("hybrid-bge-m3", _hybrid(systems[0].search, bge, order))]
    return systems


def abstention_report(lexical: LexicalIndex, data: dict) -> dict:
    """Keyword confidence (src/abstain.py) on formal-Arabic queries, the kind the agent sends to search_law.

    Tuned on the formal-Arabic answerable questions and the formal search_query of
    each unanswerable one. Dialect and English questions are reported raw, to show
    why the agent searches in formal Arabic (or why QUERY_REWRITE helps)."""
    formal = [q for q in data["questions"] if q["lang"] == "ar"]
    pos = [confidence(lexical, q["question"], law=LAW) for q in formal]
    neg = [confidence(lexical, q["search_query"], law=LAW) for q in data["unanswerable"]]
    t = tune_threshold(pos, neg)
    raw = {}
    for lang in sorted({q["lang"] for q in data["questions"]}):
        vals = [confidence(lexical, q["question"], law=LAW) for q in data["questions"] if q["lang"] == lang]
        raw[lang] = sum(c >= t["threshold"] for c in vals) / len(vals)
    return {
        **t,
        "kept_by_lang_raw_question": raw,
        "answerable_formal": {q["id"]: round(c, 4) for q, c in zip(formal, pos)},
        "unanswerable": {q["id"]: round(c, 4) for q, c in zip(data["unanswerable"], neg)},
    }


def markdown(results: dict, systems: list[System], n: int, abst: dict) -> str:
    langs = ["ar", "ar-eg", "en"]
    head = "| System | Recall@5 | Recall@10 | MRR | R@5 formal | R@5 dialect | R@5 English |\n|---|---|---|---|---|---|---|\n"
    rows = []
    for s in systems:
        r = results.get(s.name)
        if r is None:
            rows.append(f"| {s.name} | pending | | | | | ({s.skipped}) |")
            continue
        o = r["overall"]
        by = [f"{r['by_lang'][l]['recall@5']:.2f}" if l in r["by_lang"] else "-" for l in langs]
        rows.append(f"| {s.name} | {o['recall@5']:.2f} | {o['recall@10']:.2f} | {o['mrr']:.2f} | " + " | ".join(by) + " |")
    abst_md = (
        f"\nAbstention gate (keyword coverage, src/abstain.py), on formal-Arabic search queries: threshold "
        f"{abst['threshold']:.2f} keeps {abst['answerable_kept']:.0%} of {len(abst['answerable_formal'])} answerable "
        f"questions and rejects {abst['unanswerable_rejected']:.0%} of {len(abst['unanswerable'])} unanswerable ones. "
        "On the raw questions it would keep "
        + ", ".join(f"{k} {v:.0%}" for k, v in abst["kept_by_lang_raw_question"].items())
        + ".\n"
    )
    return f"{n} questions on Law 14/2025 (draft gold labels).\n\n" + head + "\n".join(rows) + "\n" + abst_md


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=RESULTS, type=Path)
    args = p.parse_args()
    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    lexical = LexicalIndex(load_all(existing([ROOT / c for c in DEFAULT_CHUNKS])))
    systems = build_systems(lexical)
    results = {}
    for s in systems:
        if s.search is None:
            print(f"skip {s.name}: {s.skipped}")
            continue
        results[s.name] = evaluate(s, data["questions"])
        o = results[s.name]["overall"]
        print(f"{s.name:14} recall@5 {o['recall@5']:.3f}  recall@10 {o['recall@10']:.3f}  MRR {o['mrr']:.3f}")
    abst = abstention_report(lexical, data)
    args.out.mkdir(parents=True, exist_ok=True)
    payload = {
        "questions": len(data["questions"]),
        "status": data["status"],
        "systems": results,
        "skipped": {s.name: s.skipped for s in systems if s.search is None},
        "abstention": abst,
    }
    (args.out / "retrieval.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md = markdown(results, systems, len(data["questions"]), abst)
    (args.out / "retrieval.md").write_text(md, encoding="utf-8")
    print()
    print(md)


if __name__ == "__main__":
    main()
