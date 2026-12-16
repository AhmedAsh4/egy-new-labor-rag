"""Embed the chunks with bge-m3 on Cloudflare Workers AI and write the NumPy index.

Run once Cloudflare credentials exist:

    export CLOUDFLARE_ACCOUNT_ID=...
    export CLOUDFLARE_API_TOKEN=...
    python -m scripts.build_index

Writes data/files/index.npz (vectors, ids, law of each row, model name and a
fingerprint of the embedded text). The API refuses an index whose fingerprint
does not match chunks.json, so rebuild after changing the chunks.
"""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.corpus import load_chunks
from src.embeddings import CloudflareEmbedder, Embedder, MissingCredentials
from src.vector_index import VectorIndex, corpus_fingerprint

ROOT = Path(__file__).resolve().parent.parent


def build(chunks_path: Path, out_path: Path, embedder: Embedder) -> VectorIndex:
    articles = load_chunks(chunks_path)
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
    p.add_argument("--chunks", default=ROOT / "data/files/chunks.json", type=Path)
    p.add_argument("--out", default=ROOT / "data/files/index.npz", type=Path)
    args = p.parse_args()
    try:
        embedder = CloudflareEmbedder()
    except MissingCredentials as e:
        sys.exit(str(e))
    index = build(args.chunks, args.out, embedder)
    print(f"Wrote {len(index)} vectors ({index.dimensions} dims, {index.model}) to {args.out}")


if __name__ == "__main__":
    main()
