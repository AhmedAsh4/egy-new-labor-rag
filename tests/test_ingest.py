"""scripts/ingest offline, against the in-memory store.

Failure test 1: a malformed PDF ends up "poison" after 3 attempts and the batch carries on.
Failure test 4: the same file loaded twice (re-run, or uploaded under another source id)
writes no duplicate chunks.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ingest.__main__ import SOURCES, load_sources
from scripts.ingest.pipeline import MAX_RETRIES, Source, chunk_id, ingest_source, run
from src.cloud.store import MemoryStore
from tests.cloud_fakes import DocEmbedder

ROOT = Path(__file__).resolve().parent.parent
OLD = ROOT / "data/files/old_law/law-12-2003.txt"
NO_SLEEP = lambda s: None  # noqa: E731


def old_source(id_: str = "law-12-2003", path: Path = OLD) -> Source:
    return Source(id_, "12/2003", path, "old-law-text")


def read(s: Source) -> bytes:
    return s.path.read_bytes()


def test_every_real_source_loads_and_matches_the_bundled_chunk_files():
    store = MemoryStore()
    out = run(store, load_sources(SOURCES), read, DocEmbedder(), sleep=NO_SLEEP)
    assert [(o.source, o.status, o.warnings) for o in out] == [("law-14-2025", "done", []), ("law-12-2003", "done", [])]
    articles = {d["article_id"] for d in store.chunks.values()}
    assert len(articles) == 576  # the same articles the API's bundled BM25 index holds
    assert {j["status"] for j in store.jobs.values()} == {"done"}
    assert all("/" not in i and "#" not in i for i in store.chunks)


@pytest.mark.parametrize("fmt,data", [("gazette-pdf", b"%PDF-1.4\n%garbage that is not a PDF\n"), ("gazette-text", "not a law at all".encode())])
def test_malformed_file_becomes_poison_and_the_batch_goes_on(fmt, data, tmp_path):
    if fmt == "gazette-pdf":
        pytest.importorskip("pdfplumber")
    bad = tmp_path / "bad.bin"
    bad.write_bytes(data)
    sources = [Source("broken", "14/2025", bad, fmt), old_source()]
    store, waits = MemoryStore(), []
    out = run(store, sources, read, DocEmbedder(), sleep=waits.append)
    assert [o.status for o in out] == ["poison", "done"]
    job = store.jobs["broken"]
    assert job["status"] == "poison" and job["retries"] == MAX_RETRIES == 3 and job["last_error"]
    assert waits == [2, 4]  # backoff between attempts, none after the last
    assert not store.chunk_ids("broken")

    again = run(store, sources, read, DocEmbedder(), sleep=NO_SLEEP)  # poison stays skipped until the file changes
    assert [o.status for o in again] == ["skipped-poison", "unchanged"]


def test_retries_survive_between_runs_and_a_new_file_resets_them(tmp_path):
    bad = tmp_path / "law.txt"
    bad.write_text("broken", encoding="utf-8")
    src = Source("law-12-2003", "12/2003", bad, "old-law-text")
    store = MemoryStore()
    store.put_job({"id": src.id, "source": src.id, "status": "failed", "retries": 2, "content_hash": __import__("hashlib").sha256(b"broken").hexdigest()})
    out = ingest_source(store, src, bad.read_bytes(), DocEmbedder(), sleep=NO_SLEEP)
    assert out.status == "poison" and store.jobs[src.id]["retries"] == 3  # one attempt left, used

    bad.write_bytes(OLD.read_bytes())  # a fixed file
    out = ingest_source(store, src, bad.read_bytes(), DocEmbedder(), sleep=NO_SLEEP)
    assert out.status == "done" and store.jobs[src.id]["retries"] == 0


def test_a_transient_failure_is_retried_within_the_run():
    class Flaky(DocEmbedder):
        def embed(self, texts):
            if self.calls == 0:
                self.calls += 1
                raise ConnectionError("model download hiccup")
            return super().embed(texts)

    store = MemoryStore()
    out = ingest_source(store, old_source(), OLD.read_bytes(), Flaky(), sleep=NO_SLEEP)
    assert out.status == "done" and store.jobs["law-12-2003"]["retries"] == 1


def test_same_file_twice_writes_no_duplicates():
    store, emb = MemoryStore(), DocEmbedder()
    first = ingest_source(store, old_source(), OLD.read_bytes(), emb, sleep=NO_SLEEP)
    rows, writes, embedded = len(store.chunks), store.writes, emb.calls
    assert first.written == rows > 0

    # 1. the same source again: unchanged, nothing written or embedded
    assert ingest_source(store, old_source(), OLD.read_bytes(), emb).status == "unchanged"
    # 2. forced: every id already exists, so still nothing written or embedded
    forced = ingest_source(store, old_source(), OLD.read_bytes(), emb, force=True)
    assert forced.status == "done" and forced.written == 0
    # 3. the same bytes uploaded as another source: recognised, not loaded
    dup = ingest_source(store, old_source("law-12-2003-copy"), OLD.read_bytes(), emb)
    assert dup.status == "duplicate" and store.jobs["law-12-2003-copy"]["duplicate_of"] == "law-12-2003"

    assert len(store.chunks) == rows and store.writes == writes and emb.calls == embedded


def test_an_edited_article_re_embeds_only_its_rows_and_drops_the_old_ones(tmp_path):
    store, emb = MemoryStore(), DocEmbedder()
    ingest_source(store, old_source(), OLD.read_bytes(), emb, sleep=NO_SLEEP)
    before = dict(store.chunks)
    text = OLD.read_text(encoding="utf-8-sig")
    marker = "المادة 47"
    i = text.index(marker)
    edited = tmp_path / "law.txt"
    edited.write_text(text[: i + len(marker)] + "\n(تعديل تجريبي)" + text[i + len(marker) :], encoding="utf-8")
    calls = emb.calls
    out = ingest_source(store, old_source(path=edited), edited.read_bytes(), emb, sleep=NO_SLEEP)
    assert out.status == "done" and out.written == out.deleted >= 1
    assert emb.calls - calls == out.written  # only the changed rows were embedded
    assert len(store.chunks) == len(before)
    changed = {d["article_id"] for i, d in store.chunks.items() if i not in before}
    assert changed and all(a.startswith("12/2003:4") for a in changed)


def test_an_unreadable_file_fails_without_stopping_the_batch(tmp_path):
    sources = [Source("gone", "14/2025", tmp_path / "missing.txt", "gazette-text"), old_source()]
    store = MemoryStore()
    out = run(store, sources, read, DocEmbedder(), sleep=NO_SLEEP)
    assert [o.status for o in out] == ["failed", "done"]


def test_chunk_ids_are_stable_and_change_with_the_model():
    a = chunk_id("law-14-2025", "m1", "1#2", "نص")
    assert a == chunk_id("law-14-2025", "m1", "1#2", "نص")
    assert a != chunk_id("law-14-2025", "m2", "1#2", "نص")  # a new model re-embeds everything
    assert a != chunk_id("law-12-2003", "m1", "1#2", "نص")
