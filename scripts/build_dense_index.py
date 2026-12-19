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

Articles longer than the model's 512-token window are split into overlapping
sub-chunks (src/chunking.py, counted with the model's own tokenizer); each row
records its parent article and search dedupes back to it.

Vectors are stored as int8, each row scaled so its largest component is ±127: one row of 384 bytes per
article or sub-chunk, roughly 300-350 KB as base64 JSON. Rebuild after the chunks change: the
file records the search index's fingerprint and the browser ignores a stale one.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.build_index import existing, load_all
from scripts.build_search_index import CASE_QUERIES
from src.chunking import OVERLAP_TOKENS, split_all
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
    p.add_argument("--overlap", default=OVERLAP_TOKENS, type=int, help="tokens shared by consecutive sub-chunks")
    p.add_argument("--check", action="store_true", help="print the top hits for the test queries")
    args = p.parse_args()

    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as e:
        raise SystemExit("Install the embedding extras first: pip install -r requirements-embed.txt") from e

    articles = load_all(existing([ROOT / c for c in DEFAULT_CHUNKS]))
    model = SentenceTransformer(args.model)
    tok = model.tokenizer

    def count(text: str) -> int:
        return len(tok(text, add_special_tokens=False)["input_ids"])

    # keep 2 tokens for <s> and </s>
    chunks = split_all(articles, count, max_tokens=model.max_seq_length - 2, overlap=args.overlap, prefix=DOC_PREFIX)
    split = len({c.parent for c in chunks if c.id != c.parent})
    print(f"{len(articles)} articles -> {len(chunks)} rows ({split} long articles split)")
    texts = [DOC_PREFIX + c.text for c in chunks]
    vectors = model.encode(texts, batch_size=args.batch_size, normalize_embeddings=True, show_progress_bar=True)
    index = DenseIndex(
        [c.id for c in chunks],
        [c.law for c in chunks],
        quantize(vectors),
        {
            "model": args.model,
            "browser_model": args.browser_model,
            "query_prefix": QUERY_PREFIX,
            "doc_prefix": DOC_PREFIX,
            # Same fingerprint as search-index.json: both must come from the same chunks.
            "fingerprint": corpus_fingerprint([document_text(a) for a in articles]),
            "max_tokens": model.max_seq_length,
        },
        [c.parent for c in chunks],
    )
    args.out.write_text(json.dumps(index.to_dict(), separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {len(chunks)} × {index.dimensions} vectors ({args.out.stat().st_size / 1024:.0f} KB) to {args.out}")

    if args.check:
        for q, law in CASE_QUERIES:
            qv = model.encode([QUERY_PREFIX + q], normalize_embeddings=True)[0]
            print(q, law, [h.id for h in index.search(qv, 5, law=law)])


if __name__ == "__main__":
    main()
