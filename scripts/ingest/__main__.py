"""Load the laws into Cosmos DB: python -m scripts.ingest

    python -m scripts.ingest                      # every source in data/sources.json
    python -m scripts.ingest --only law-12-2003   # one source
    python -m scripts.ingest --force              # re-run sources whose file hasn't changed
    python -m scripts.ingest --dry-run            # in memory, no Cosmos: parse, chunk, embed, report
    python -m scripts.ingest --recheck            # also look for upstream changes (the weekly cron)

Needs ``pip install -r requirements-ingest.txt``, the e5 model (``python -m scripts.fetch_model``,
or E5_MODEL_DIR), and for the real run COSMOS_ENDPOINT plus a signed-in Azure CLI (GitHub Actions
signs in with OIDC; there is no stored password or account key).

Exit status: 0 when every source is done, unchanged or a duplicate; 2 when a source became
poison in this run (the batch still finished), so the workflow shows red.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import urllib.request
from pathlib import Path

from scripts.ingest.pipeline import Source, run

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data/sources.json"
MODEL_DIR = ROOT / "models/multilingual-e5-small"
MODEL_NAME = "Xenova/multilingual-e5-small (onnx q8)"


class OnnxDocEmbedder:
    """The same 8-bit e5 model the API embeds questions with, so both sides share one vector space."""

    def __init__(self, model_dir: Path) -> None:
        from src.onnx_embedder import OnnxE5Embedder

        self.e5 = OnnxE5Embedder(model_dir, prefix="")
        self.name = MODEL_NAME

    def count(self, text: str) -> int:
        return len(self.e5.token_ids(text, add_special_tokens=False))

    def embed(self, texts: list[str]) -> list[list[float]]:
        # One at a time: the 8-bit model quantizes activations per batch, so padding would nudge
        # vectors away from the one-at-a-time query vectors (see scripts/build_dense_index.py).
        out = []
        for i, t in enumerate(texts, 1):
            out.append(self.e5.embed([t])[0].tolist())
            if i % 100 == 0 or i == len(texts):
                print(f"  embedded {i}/{len(texts)}", flush=True)
        return out


def load_sources(path: Path) -> list[Source]:
    d = json.loads(path.read_text(encoding="utf-8"))
    return [
        Source(s["id"], s["law"], ROOT / s["path"], s["format"], ROOT / s["chunks"] if s.get("chunks") else None, s.get("url"))
        for s in d["sources"]
    ]


def recheck_upstream(store, sources: list[Source]) -> list[str]:
    """Hash each source's upstream page and note a change. A page isn't a clean law text, so a change
    is flagged for a person to review (then they update data/ and the push re-ingests); an unreachable
    site counts as "unchanged, try next week"."""
    notes = []
    for s in sources:
        if not s.url:
            continue
        try:
            req = urllib.request.Request(s.url, headers={"User-Agent": "labour-law-rag-recheck"})
            with urllib.request.urlopen(req, timeout=20) as r:
                h = hashlib.sha256(r.read()).hexdigest()
        except OSError as e:
            notes.append(f"{s.id}: upstream unreachable ({type(e).__name__}); unchanged, try next week")
            continue
        meta = store.get_source(f"upstream-{s.id}") or {"id": f"upstream-{s.id}"}
        if meta.get("hash") and meta["hash"] != h:
            notes.append(f"{s.id}: upstream page changed since the last check; review {s.url} and update {s.path.relative_to(ROOT)}")
        elif not meta.get("hash"):
            notes.append(f"{s.id}: upstream hash recorded for the first time")
        meta["hash"] = h
        store.put_source(meta)
    return notes


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sources", type=Path, default=SOURCES)
    p.add_argument("--only", nargs="*", help="source ids to run")
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="use an in-memory store instead of Cosmos")
    p.add_argument("--recheck", action="store_true", help="also check each source's upstream url")
    p.add_argument("--model-dir", type=Path, default=Path(os.environ.get("E5_MODEL_DIR") or MODEL_DIR))
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.dry_run:
        from src.cloud.store import MemoryStore

        store = MemoryStore()
    else:
        from src.cloud.store import CosmosStore

        store = CosmosStore.from_env("ingest")
    sources = load_sources(args.sources)
    embedder = OnnxDocEmbedder(args.model_dir)
    outcomes = run(store, sources, lambda s: s.path.read_bytes(), embedder, force=args.force, only=set(args.only) if args.only else None)
    notes = recheck_upstream(store, sources) if args.recheck else []

    lines = ["| source | status | rows | written | deleted | note |", "|---|---|---|---|---|---|"]
    for o in outcomes:
        lines.append(f"| {o.source} | {o.status} | {o.rows} | {o.written} | {o.deleted} | {'; '.join([o.error, *o.warnings]).strip('; ')} |")
    report = "\n".join(lines + [""] + [f"- {n}" for n in notes])
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Ingestion\n\n" + report + "\n")
    return 2 if any(o.status == "poison" for o in outcomes) else 0


if __name__ == "__main__":
    sys.exit(main())
