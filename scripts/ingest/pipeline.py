"""Parse → chunk → embed → upsert, with a job record per source standing in for a queue.

Every source in data/sources.json gets a document in Cosmos ``ops/jobs``:

    {id, source, status, retries, last_error, content_hash, rows, updated_at}

``status`` moves pending → running → done, or → failed when an attempt raises. Each source
gets up to :data:`MAX_RETRIES` attempts (a few seconds apart, and the count survives between
runs); after the last one it is ``poison`` and stays skipped until its file changes. One bad
source never stops the batch (failure test 1). A file whose bytes match a source that is
already loaded is marked ``duplicate`` instead of being loaded again.

Chunk ids are ``sha256(source id | model | row id | text)``, so re-running, or uploading the
same file twice, writes nothing new (failure test 4). Only rows whose id isn't in Cosmos yet are
embedded, and rows that disappeared from a source are deleted.
"""

from __future__ import annotations

import hashlib
import logging
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from src.chunking import OVERLAP_TOKENS, split_all
from src.corpus import Article, parse, parse_old_law, validate, validate_old_law
from src.lexical import document_text
from src.vector_index import corpus_fingerprint

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
DOC_PREFIX = "passage: "
MAX_TOKENS = 510  # the model reads 512; two go to <s> and </s>


class Embedder(Protocol):
    name: str

    def count(self, text: str) -> int: ...
    def embed(self, texts: list[str]) -> list[list[float]]: ...


@dataclass
class Source:
    id: str
    law: str
    path: Path
    format: str
    chunks: Path | None = None
    url: str | None = None


# --- parsers ------------------------------------------------------------------------------------


def pdf_text(data: bytes) -> str:
    """Text of a Gazette PDF, fixed up as data/extract_text_from_pdf.py does (needs requirements-ingest.txt)."""
    import io

    import arabic_reshaper
    import pdfplumber
    from bidi.algorithm import get_display

    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            raw = page.extract_text()
            if raw:
                pages.append(get_display(arabic_reshaper.reshape(raw)))
    if not pages:
        raise ValueError("the PDF has no extractable text (a scan?)")
    return "\n".join(pages)


def parse_gazette(text: str) -> list[Article]:
    articles = parse(text)
    validate(articles)
    return articles


def parse_old(text: str) -> list[Article]:
    articles = parse_old_law(text)
    missing = validate_old_law(articles)
    if missing:
        raise ValueError(f"old-law articles missing: {missing[:20]}")
    return articles


PARSERS: dict[str, Callable[[bytes], list[Article]]] = {
    "gazette-text": lambda b: parse_gazette(b.decode("utf-8-sig")),
    "gazette-pdf": lambda b: parse_gazette(pdf_text(b)),
    "old-law-text": lambda b: parse_old(b.decode("utf-8-sig")),
}


# --- chunk documents ----------------------------------------------------------------------------


def chunk_id(source_id: str, model: str, row_id: str, text: str) -> str:
    """Idempotent id: the same source, model and text always give the same id (Cosmos ids can't hold '/' or '#')."""
    return hashlib.sha256(f"{source_id}|{model}|{row_id}|{text}".encode("utf-8")).hexdigest()[:40]


def chunk_docs(source: Source, articles: list[Article], embedder: Embedder) -> list[dict]:
    rows = split_all(articles, embedder.count, max_tokens=MAX_TOKENS, overlap=OVERLAP_TOKENS, prefix=DOC_PREFIX)
    return [
        {"id": chunk_id(source.id, embedder.name, r.id, r.text), "row": r.id, "article_id": r.parent, "law": r.law, "source": source.id, "text": r.text}
        for r in rows
    ]


# --- jobs ---------------------------------------------------------------------------------------


@dataclass
class Outcome:
    source: str
    status: str  # done | unchanged | duplicate | failed | poison | skipped-poison
    written: int = 0
    deleted: int = 0
    rows: int = 0
    error: str = ""
    warnings: list[str] = field(default_factory=list)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load(store, source: Source, data: bytes, embedder: Embedder) -> Outcome:
    articles = PARSERS[source.format](data)
    if any(a.law != source.law for a in articles):
        raise ValueError(f"parsed articles are not all law {source.law}")
    docs = chunk_docs(source, articles, embedder)
    wanted = {d["id"] for d in docs}
    existing = store.chunk_ids(source.id)
    new = [d for d in docs if d["id"] not in existing]
    if new:
        vectors = embedder.embed([DOC_PREFIX + d["text"] for d in new])
        for d, v in zip(new, vectors):
            d["embedding"] = [round(float(x), 6) for x in v]
            d["model"] = embedder.name
            d["ingested_at"] = now_iso()
    written = store.upsert_chunks(new)
    stale = {i: law for i, law in existing.items() if i not in wanted}
    deleted = store.delete_chunks(stale) if stale else 0
    out = Outcome(source.id, "done", written, deleted, len(docs))
    fp = corpus_fingerprint([document_text(a) for a in articles])
    if source.chunks and source.chunks.exists():
        # The API bundles the chunk files for BM25: they must come from the same text as the vectors.
        from src.corpus import load_chunks

        bundled = corpus_fingerprint([document_text(a) for a in load_chunks(source.chunks)])
        if bundled != fp:
            out.warnings.append(f"{source.chunks} differs from {source.path}: run python -m scripts.build_chunks and commit it")
    store.put_source({"id": source.id, "law": source.law, "articles": len(articles), "rows": len(docs), "fingerprint": fp, "model": embedder.name, "updated_at": now_iso()})
    return out


def ingest_source(store, source: Source, data: bytes, embedder: Embedder, force: bool = False, sleep: Callable[[float], None] = time.sleep) -> Outcome:
    content_hash = hashlib.sha256(data).hexdigest()
    job = store.get_job(source.id) or {"id": source.id, "source": source.id, "status": "pending", "retries": 0, "last_error": None}
    if job.get("content_hash") != content_hash:
        job.update(content_hash=content_hash, retries=0, last_error=None)  # a new file gets fresh retries
    elif not force:
        if job.get("status") in ("done", "duplicate"):
            return Outcome(source.id, "unchanged", rows=job.get("rows", 0))
        if job.get("status") == "poison":
            return Outcome(source.id, "skipped-poison", error=job.get("last_error") or "")

    twin = next((j for j in store.list_jobs() if j["id"] != source.id and j.get("content_hash") == content_hash and j.get("status") == "done"), None)
    if twin and not force:
        job.update(status="duplicate", duplicate_of=twin["id"], updated_at=now_iso())
        store.put_job(job)
        return Outcome(source.id, "duplicate", error=f"same file as {twin['id']}")

    while job["retries"] < MAX_RETRIES:
        job.update(status="running", updated_at=now_iso())
        store.put_job(job)
        try:
            out = _load(store, source, data, embedder)
        except Exception as e:  # noqa: BLE001 - recorded on the job, never raised: the batch goes on
            job["retries"] += 1
            job["last_error"] = f"{type(e).__name__}: {e}"[:500]
            job["status"] = "poison" if job["retries"] >= MAX_RETRIES else "failed"
            job["updated_at"] = now_iso()
            store.put_job(job)
            logger.warning("%s attempt %d failed: %s\n%s", source.id, job["retries"], e, traceback.format_exc(limit=3))
            if job["status"] == "poison":
                return Outcome(source.id, "poison", error=job["last_error"])
            sleep(2 ** job["retries"])
            continue
        job.update(status="done", rows=out.rows, last_error=None, updated_at=now_iso())
        store.put_job(job)
        return out
    return Outcome(source.id, "poison", error=job.get("last_error") or "")


def run(store, sources: list[Source], read: Callable[[Source], bytes], embedder: Embedder, force: bool = False, only: set[str] | None = None, sleep: Callable[[float], None] = time.sleep) -> list[Outcome]:
    """Every source in turn; a source that can't even be read becomes a failed attempt like any other."""
    outcomes = []
    for s in sources:
        if only and s.id not in only:
            continue
        try:
            data = read(s)
        except OSError as e:
            data = None
            err = e
        if data is None:
            job = store.get_job(s.id) or {"id": s.id, "source": s.id, "retries": 0}
            job.update(status="failed", last_error=f"cannot read {s.path}: {err}", updated_at=now_iso())
            store.put_job(job)
            outcomes.append(Outcome(s.id, "failed", error=job["last_error"]))
            continue
        outcomes.append(ingest_source(store, s, data, embedder, force=force, sleep=sleep))
    return outcomes
