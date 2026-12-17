"""Rebuild the article chunks from the law texts.

    python -m scripts.build_chunks
    python -m scripts.build_chunks --old-text data/files/old_law/law-12-2003.txt

Law 14/2025 must give enactment articles 1-13 and articles 1-298. For Law 12/2003
the script reports any article numbers missing from the expected range.
"""

import argparse
from pathlib import Path

from src.corpus import load_law_text, parse_old_law, save_chunks, validate_old_law

ROOT = Path(__file__).resolve().parent.parent
OLD_CHUNKS = ROOT / "data/files/chunks_12_2003.json"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--text", default=ROOT / "data/files/labor law.txt", type=Path)
    p.add_argument("--out", default=ROOT / "data/files/chunks.json", type=Path)
    p.add_argument("--old-text", type=Path, help="Law 12/2003 text; skipped when not given")
    p.add_argument("--old-out", default=OLD_CHUNKS, type=Path)
    args = p.parse_args()

    articles = load_law_text(args.text)
    save_chunks(articles, args.out)
    issuance = sum(a.kind == "issuance" for a in articles)
    print(f"Law 14/2025: {len(articles)} chunks ({issuance} enactment, {len(articles) - issuance} articles) -> {args.out}")

    if args.old_text:
        old = parse_old_law(args.old_text.read_text(encoding="utf-8-sig"))
        missing = validate_old_law(old)
        save_chunks(old, args.old_out)
        n_iss = sum(a.kind == "issuance" for a in old)
        print(f"Law 12/2003: {len(old)} chunks ({n_iss} enactment, {len(old) - n_iss} articles) -> {args.old_out}")
        if missing:
            print(f"Missing old-law articles ({len(missing)}): {missing}")


if __name__ == "__main__":
    main()
