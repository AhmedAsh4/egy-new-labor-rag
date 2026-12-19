"""Write the browser's keyword-search index: frontend/public/search-index.json.

Built from the chunk files of every law present, with no model and no API key.
The frontend loads it on first search and scores queries in the browser
(frontend/src/lib/search.ts); the agent builds the same index in memory.

    python -m scripts.build_search_index
"""

import argparse
import json
from pathlib import Path

from src.lexical import LexicalIndex, document_text
from src.rag import DEFAULT_CHUNKS
from src.vector_index import corpus_fingerprint
from scripts.build_index import existing, load_all

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend/public/search-index.json"
CASES = ROOT / "tests/data/search_cases.json"
HYBRID_CASES = ROOT / "tests/data/hybrid_cases.json"
NORMALIZE_CASES = ROOT / "tests/data/normalize_cases.json"

# Inputs for Python/TypeScript normalisation parity: each rule, then mixed text.
NORMALIZE_INPUTS = [
    "أجر إجازة آخر ٱلعامل",  # hamza/madda alef forms -> ا
    "مكافأة نهاية الخدمة",  # ة -> ه
    "مستشفى على حتى",  # ى -> ي
    "الأجْرُ الإضافيُّ",  # harakat
    "الإجــــــازة",  # tatweel
    "مسؤول هيئة سائق",  # ؤ -> و, ئ -> ي
    # content words whose stem equals a stopword: kept (were dropped before)
    "الهيئة القومية للتأمين الاجتماعي والهيئات",
    "خمسة وثلاثين بالمائة من الأجر لفئات العمال",
    "حقوق الغير والأجر الكلي في موعد معين وتسوية ودية",
    # function words with clitics: still dropped
    "وذلك فيها منه عليه كلها وغيرها انها وكانت ولها",
    "مادة ١٢٤ و۱۲۵ والفقرة 3",  # Arabic-Indic and Persian digits
    "کارگر یک",  # Persian kaf and ya
    "Annual LEAVE, Article 124!",  # Latin lowercase, punctuation dropped
    "ﻻ ﷲ",  # presentation forms (NFKC)
    "العاملين والعاملات بالمنشأة وللعامل",  # prefixes and suffixes
    "إزاي آخد إجازتي اللي فاتت؟",  # dialect: stopwords and clitics
    "في من على",  # stopwords only
]

# Queries whose Python results the frontend test must reproduce exactly.
CASE_QUERIES = [
    ("مهلة الإخطار إنهاء العقد غير محدد المدة", "14/2025"),
    ("ساعات العمل الإضافية الليلية", "14/2025"),
    ("إجازة الوضع للمرأة العاملة", "14/2025"),
    ("الإجازة السنوية", "14/2025"),
    ("تشغيل الأطفال", "12/2003"),
    ("التعويض عن إنهاء العقد دون مبرر مشروع", "12/2003"),
    ("الأجـــر الإضافيّ ٣٥٪", None),
    ("وبالأجور والعلاوات", None),
    ("annual leave", None),
    ("في من على", None),
]


def cases(chunk_paths: list[Path]) -> list[dict]:
    index = LexicalIndex(load_all(chunk_paths))
    out = []
    for q, law in CASE_QUERIES:
        hits = index.search(q, 5, law=law)
        out.append({"query": q, "law": law, "ids": [h.id for h in hits], "scores": [round(h.score, 6) for h in hits]})
    return out


RRF_CASES = [
    [["a", "b", "c"], ["c", "d", "a"]],
    [["a"], ["b"]],
    [["x", "y"], []],
    [[], ["z", "y", "x"]],
    [["p", "q", "r", "s"], ["s", "r", "q", "p"]],
]


def hybrid_cases(chunk_paths: list[Path]) -> dict:
    """Fixtures for Python/TypeScript parity of RRF and hybrid search.

    The dense vectors are random (16 dimensions, fixed seed), not a model's:
    the point is that both implementations rank and fuse them identically.
    Long articles are split as for a 200-token model, so some articles have
    several rows and search must dedupe them back to the article.
    """
    import numpy as np

    from src.chunking import split_all
    from src.hybrid import DenseIndex, hybrid_search, quantize, rrf

    articles = load_all(chunk_paths)
    lexical = LexicalIndex(articles)
    rng = np.random.default_rng(14_2025)
    chunks = split_all(articles, max_tokens=200, overlap=32)
    dense = DenseIndex(
        [c.id for c in chunks],
        [c.law for c in chunks],
        quantize(rng.standard_normal((len(chunks), 16))),
        {"model": "random-test-vectors"},
        [c.parent for c in chunks],
    )
    queries = []
    for q, law in CASE_QUERIES:
        qv = [round(float(x), 6) for x in rng.standard_normal(16)]
        queries.append(
            {
                "query": q,
                "law": law,
                "vector": qv,
                "dense_ids": [h.id for h in dense.search(qv, 10, law=law)],
                "hybrid": [[i, round(s, 12)] for i, s in hybrid_search(lexical, dense, q, qv, 5, law)],
            }
        )
    return {
        "rrf": [{"rankings": r, "fused": [[i, round(s, 12)] for i, s in rrf(r)]} for r in RRF_CASES],
        "dense": dense.to_dict(),
        "queries": queries,
    }


def normalize_cases() -> list[dict]:
    from src.lexical import normalize_search, tokenize

    return [{"input": t, "normalized": normalize_search(t), "tokens": tokenize(t)} for t in NORMALIZE_INPUTS]


def build(chunk_paths: list[Path]) -> dict:
    articles = load_all(chunk_paths)
    index = LexicalIndex(articles)
    return index.to_json_dict(articles, corpus_fingerprint([document_text(a) for a in articles]))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=OUT, type=Path)
    args = p.parse_args()
    paths = existing([ROOT / c for c in DEFAULT_CHUNKS])
    data = build(paths)
    args.out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    size = args.out.stat().st_size / 1024
    print(f"Wrote {len(data['docs'])} articles, {len(data['terms'])} terms ({size:.0f} KB) to {args.out}")
    CASES.write_text(json.dumps(cases(paths), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {len(CASE_QUERIES)} test cases to {CASES}")
    HYBRID_CASES.write_text(json.dumps(hybrid_cases(paths), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote hybrid test cases to {HYBRID_CASES}")
    NORMALIZE_CASES.write_text(json.dumps(normalize_cases(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote normalisation cases to {NORMALIZE_CASES}")


if __name__ == "__main__":
    main()
