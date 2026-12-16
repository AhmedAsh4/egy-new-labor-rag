"""Rebuild data/files/chunks.json from the law text.

    python -m scripts.build_chunks

Fails if the split does not give enactment articles 1-13 and articles 1-298.
"""

import argparse
from pathlib import Path

from src.corpus import load_law_text, save_chunks

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--text", default=ROOT / "data/files/labor law.txt", type=Path)
    p.add_argument("--out", default=ROOT / "data/files/chunks.json", type=Path)
    args = p.parse_args()
    articles = load_law_text(args.text)
    save_chunks(articles, args.out)
    issuance = sum(a.kind == "issuance" for a in articles)
    print(f"Wrote {len(articles)} chunks ({issuance} enactment articles, {len(articles) - issuance} law articles) to {args.out}")


if __name__ == "__main__":
    main()
