"""Build the Law 14/2025 → Law 12/2003 article mapping (data/files/article_map.json).

Needs both laws' chunks and the shared index (scripts/build_chunks.py,
scripts/build_index.py). With an LLM key the pairs are checked by the model;
with --no-llm they are kept as similarity-only "unverified" pairs.

    python -m scripts.map_articles            # bge-m3 similarity + LLM check
    python -m scripts.map_articles --no-llm   # similarity only
"""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.corpus import OLD_LAW_ID
from src.llm import LLMNotConfigured, make_chat_model
from src.mapping import K_CANDIDATES, MIN_SIMILARITY, build_mapping
from src.rag import LaborRAG

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/files/article_map.json"


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=OUT, type=Path)
    p.add_argument("--k", default=K_CANDIDATES, type=int, help="old-law candidates per article")
    p.add_argument("--no-llm", action="store_true")
    p.add_argument("--min-similarity", default=MIN_SIMILARITY, type=float, help="without an LLM, leave pairs below this cosine score unpaired")
    args = p.parse_args()

    rag = LaborRAG()
    if OLD_LAW_ID not in rag.laws:
        sys.exit("Law 12/2003 chunks are missing: see data/files/old_law/README.md")
    if rag.index is None:
        sys.exit("No index: run python -m scripts.build_index first")
    llm = None
    if not args.no_llm:
        try:
            llm = make_chat_model()
        except LLMNotConfigured as e:
            sys.exit(f"{e} Or pass --no-llm.")
    mapping = build_mapping(rag.articles, rag.index, llm, k=args.k, min_similarity=args.min_similarity)
    args.out.write_text(mapping.to_json() + "\n", encoding="utf-8")
    counts = {}
    for pair in mapping.pairs:
        counts[pair.relation] = counts.get(pair.relation, 0) + 1
    print(f"Wrote {len(mapping.pairs)} pairs {counts}, {len(mapping.removed_old)} old articles unmatched -> {args.out}")


if __name__ == "__main__":
    main()
