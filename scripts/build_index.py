"""Embed every law's chunks with bge-m3 on Cloudflare Workers AI and write one NumPy index.

Run once Cloudflare credentials exist:

    export CLOUDFLARE_ACCOUNT_ID=...
    export CLOUDFLARE_API_TOKEN=...
    python -m scripts.build_index

Embeds data/files/chunks.json (Law 14/2025) and, when present,
data/files/chunks_12_2003.json (Law 12/2003). Each row records its law, so
retrieval can filter by law. The API refuses an index whose fingerprint does not
match the chunk files, so rebuild after changing them.
"""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.corpus import Article, load_chunks
from src.embeddings import CloudflareEmbedder, Embedder, MissingCredentials
from src.vector_index import VectorIndex, corpus_fingerprint

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHUNKS = [ROOT / "data/files/chunks.json", ROOT / "data/files/chunks_12_2003.json"]


def existing(paths: list[Path]) -> list[Path]:
    return [p for p in paths if Path(p).exists()]


def load_all(paths: list[Path]) -> list[Article]:
    return [a for p in paths for a in load_chunks(p)]


def build(chunk_paths: Path | list[Path], out_path: Path, embedder: Embedder) -> VectorIndex:
    paths = [chunk_paths] if isinstance(chunk_paths, (str, Path)) else list(chunk_paths)
    articles = load_all(paths)
    texts = [a.embedding_text for a in articles]
    vectors = embedder.embed(texts)
    index = VectorIndex(
        ids=[a.id for a in articles],
        laws=[a.law for a in articles],
        vectors=vectors,
        model=embedder.model,
        fingerprint=corpus_fingerprint(texts),
    )
    index.save(out_path)
    return index


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chunks", nargs="+", type=Path, default=None, help="chunk files (default: every law present)")
    p.add_argument("--out", default=ROOT / "data/files/index.npz", type=Path)
    args = p.parse_args()
    paths = args.chunks or existing(DEFAULT_CHUNKS)
    try:
        embedder = CloudflareEmbedder()
    except MissingCredentials as e:
        sys.exit(str(e))
    index = build(paths, args.out, embedder)
    laws = sorted(set(index.laws.tolist()))
    print(f"Wrote {len(index)} vectors ({index.dimensions} dims, {index.model}, laws {laws}) to {args.out}")


if __name__ == "__main__":
    main()
