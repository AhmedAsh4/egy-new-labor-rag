"""Embed every article for the browser's hybrid search: frontend/public/search-dense.json.

Run this where the model can be downloaded (a PC or Google Colab), then commit
the output. It needs ``pip install -r requirements-embed.txt``; the first run
downloads intfloat/multilingual-e5-small (about 470 MB of PyTorch weights).

    python -m scripts.build_dense_index            # CPU is fine: ~1-3 min for 576 articles
    python -m scripts.build_dense_index --check    # also print the top hits for a few queries

The browser embeds queries with the ONNX copy of the same model
(Xenova/multilingual-e5-small, 8-bit, ~118 MB, cached after the first use), so
document and query vectors share one space. E5 expects the prefixes
"passage: " and "query: "; both sides add them.

Vectors are stored as int8, each row scaled so its largest component is ±127: 576 × 384 bytes, about
300 KB as base64 JSON (~250 KB gzipped). Rebuild after the chunks change: the
file records the search index's fingerprint and the browser ignores a stale one.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.build_index import existing, load_all
from scripts.build_search_index import CASE_QUERIES
from src.hybrid import DenseIndex, quantize
from src.lexical import document_text
from src.rag import DEFAULT_CHUNKS
from src.vector_index import corpus_fingerprint

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend/public/search-dense.json"

MODEL = "intfloat/multilingual-e5-small"
BROWSER_MODEL = "Xenova/multilingual-e5-small"
DOC_PREFIX = "passage: "
QUERY_PREFIX = "query: "


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=OUT, type=Path)
    p.add_argument("--model", default=MODEL)
    p.add_argument("--browser-model", default=BROWSER_MODEL, help="Transformers.js id of the same model, for query embedding")
    p.add_argument("--batch-size", default=16, type=int)
    p.add_argument("--check", action="store_true", help="print the top hits for the test queries")
    args = p.parse_args()

    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as e:
        raise SystemExit("Install the embedding extras first: pip install -r requirements-embed.txt") from e

    articles = load_all(existing([ROOT / c for c in DEFAULT_CHUNKS]))
    model = SentenceTransformer(args.model)
    texts = [DOC_PREFIX + a.embedding_text for a in articles]
    vectors = model.encode(texts, batch_size=args.batch_size, normalize_embeddings=True, show_progress_bar=True)
    index = DenseIndex(
        [a.id for a in articles],
        [a.law for a in articles],
        quantize(vectors),
        {
            "model": args.model,
            "browser_model": args.browser_model,
            "query_prefix": QUERY_PREFIX,
            "doc_prefix": DOC_PREFIX,
            # Same fingerprint as search-index.json: both must come from the same chunks.
            "fingerprint": corpus_fingerprint([document_text(a) for a in articles]),
        },
    )
    args.out.write_text(json.dumps(index.to_dict(), separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {len(articles)} × {index.dimensions} vectors ({args.out.stat().st_size / 1024:.0f} KB) to {args.out}")

    if args.check:
        for q, law in CASE_QUERIES:
            qv = model.encode([QUERY_PREFIX + q], normalize_embeddings=True)[0]
            print(q, law, [h.id for h in index.search(qv, 5, law=law)])


if __name__ == "__main__":
    main()
