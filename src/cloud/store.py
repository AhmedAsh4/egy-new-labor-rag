"""Where the deployed app keeps its data: Cosmos DB for NoSQL on the free tier.

Layout (Phase 1 plan, approved):

* database ``rag``, container ``chunks``: 400 RU/s of its own, partition key ``/law``, with a
  vector index on ``/embedding`` (quantizedFlat, 384 dims, cosine). Dedicated throughput because
  Cosmos vector search doesn't run in a shared-throughput database.
* database ``ops``, 600 RU/s shared by four containers:
  ``jobs`` (``/id``), ``ratelimit`` (``/id``, TTL), ``telemetry`` (``/day``, TTL) and ``sources`` (``/id``).

400 + 600 = 1000 RU/s, exactly the free tier's allowance: one more provisioned RU/s would bill.
The containers are created by Ahmed's Bicep (learning mode), not by this code: a missing
container is an error here, never something to create on the fly (creating one with its own
throughput would push the account past the free 1000 RU/s).

:class:`MemoryStore` has the same methods, for tests and for running the API without Azure.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Iterable, Protocol

RAG_DB, OPS_DB = "rag", "ops"
CHUNKS, JOBS, RATELIMIT, TELEMETRY, SOURCES = "chunks", "jobs", "ratelimit", "telemetry", "sources"


@dataclass
class VectorRow:
    id: str  # chunk id (hash)
    article_id: str  # the article it belongs to; several rows when a long article was split
    law: str
    score: float  # cosine similarity, higher is closer


class StoreUnavailable(RuntimeError):
    """Cosmos could not be reached or kept throttling after the SDK's retries."""


class Store(Protocol):
    def vector_search(self, vector: list[float], top: int, law: str | None) -> list[VectorRow]: ...
    def chunk_ids(self, source: str) -> dict[str, str]: ...  # id -> law
    def upsert_chunks(self, docs: Iterable[dict]) -> int: ...
    def delete_chunks(self, ids: dict[str, str]) -> int: ...
    def get_job(self, job_id: str) -> dict | None: ...
    def put_job(self, doc: dict) -> None: ...
    def list_jobs(self) -> list[dict]: ...
    def incr(self, key: str, ttl: int) -> int: ...
    def add_telemetry(self, doc: dict) -> None: ...
    def telemetry_since(self, since_ts: float, days: list[str]) -> list[dict]: ...
    def get_source(self, source_id: str) -> dict | None: ...
    def put_source(self, doc: dict) -> None: ...


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


class MemoryStore:
    """The same contract as :class:`CosmosStore`, in a dict. TTLs are honoured on read."""

    def __init__(self) -> None:
        self.chunks: dict[str, dict] = {}
        self.jobs: dict[str, dict] = {}
        self.counters: dict[str, tuple[int, float]] = {}  # key -> (count, expires_at)
        self.telemetry: list[dict] = []
        self.sources: dict[str, dict] = {}
        self.writes = 0  # chunk writes, so tests can see that a re-run wrote nothing

    def vector_search(self, vector: list[float], top: int, law: str | None) -> list[VectorRow]:
        rows = [VectorRow(d["id"], d["article_id"], d["law"], cosine(vector, d["embedding"])) for d in self.chunks.values() if law is None or d["law"] == law]
        rows.sort(key=lambda r: -r.score)
        return rows[:top]

    def chunk_ids(self, source: str) -> dict[str, str]:
        return {i: d["law"] for i, d in self.chunks.items() if d["source"] == source}

    def upsert_chunks(self, docs: Iterable[dict]) -> int:
        n = 0
        for d in docs:
            self.chunks[d["id"]] = dict(d)
            n += 1
        self.writes += n
        return n

    def delete_chunks(self, ids: dict[str, str]) -> int:
        return sum(self.chunks.pop(i, None) is not None for i in ids)

    def get_job(self, job_id: str) -> dict | None:
        d = self.jobs.get(job_id)
        return dict(d) if d else None

    def put_job(self, doc: dict) -> None:
        self.jobs[doc["id"]] = dict(doc)

    def list_jobs(self) -> list[dict]:
        return [dict(d) for d in self.jobs.values()]

    def incr(self, key: str, ttl: int) -> int:
        now = time.time()
        count, expires = self.counters.get(key, (0, 0.0))
        if expires <= now:
            count, expires = 0, now + ttl
        self.counters[key] = (count + 1, expires)
        return count + 1

    def add_telemetry(self, doc: dict) -> None:
        self.telemetry.append(dict(doc))

    def telemetry_since(self, since_ts: float, days: list[str]) -> list[dict]:
        return [d for d in self.telemetry if d["ts"] >= since_ts and d["day"] in days]

    def get_source(self, source_id: str) -> dict | None:
        d = self.sources.get(source_id)
        return dict(d) if d else None

    def put_source(self, doc: dict) -> None:
        self.sources[doc["id"]] = dict(doc)


def credential_from_env():
    """How this process signs in to Cosmos, without any account key.

    * The API (SWA managed functions have no managed identity): an Entra service principal's
      client secret, from the SWA app settings AZURE_TENANT_ID / AZURE_CLIENT_ID / AZURE_CLIENT_SECRET.
    * Ingestion in GitHub Actions: the Azure CLI session that azure/login opened with OIDC.
    * The local Cosmos emulator: its published well-known key in COSMOS_KEY. The real account sets
      disableLocalAuth, so no key works there.
    """
    key = os.environ.get("COSMOS_KEY")
    if key:
        return key
    if os.environ.get("AZURE_CLIENT_SECRET"):
        from src.cloud.aad import ClientSecretToken  # not azure-identity: ~20 MB less in a 250 MB app

        return ClientSecretToken(os.environ["AZURE_TENANT_ID"], os.environ["AZURE_CLIENT_ID"], os.environ["AZURE_CLIENT_SECRET"])
    from azure.identity import AzureCliCredential

    return AzureCliCredential()


# Throttling (429) is retried by the SDK itself, honouring Cosmos's retry-after header.
# The API has a 45 s request budget on SWA, so it gives up sooner than ingestion does.
RETRY = {
    "api": {"retry_throttle_total": 4, "retry_throttle_backoff_max": 6},
    "ingest": {"retry_throttle_total": 30, "retry_throttle_backoff_max": 120},
}


class CosmosStore:
    def __init__(self, endpoint: str, credential: Any, role: str = "api", **client_kwargs: Any) -> None:
        from azure.cosmos import CosmosClient

        kwargs = {**RETRY[role], **client_kwargs}
        if endpoint.startswith(("https://localhost", "https://127.0.0.1")):
            kwargs.setdefault("connection_verify", False)  # the emulator's self-signed certificate, local only
        self.client = CosmosClient(endpoint, credential=credential, **kwargs)
        rag, ops = self.client.get_database_client(RAG_DB), self.client.get_database_client(OPS_DB)
        self.c_chunks = rag.get_container_client(CHUNKS)
        self.c_jobs = ops.get_container_client(JOBS)
        self.c_rate = ops.get_container_client(RATELIMIT)
        self.c_tel = ops.get_container_client(TELEMETRY)
        self.c_src = ops.get_container_client(SOURCES)

    @classmethod
    def from_env(cls, role: str = "api") -> "CosmosStore":
        endpoint = os.environ.get("COSMOS_ENDPOINT")
        if not endpoint:
            raise StoreUnavailable("COSMOS_ENDPOINT is not set")
        return cls(endpoint, credential_from_env(), role)

    # --- chunks -------------------------------------------------------------------------------

    def vector_search(self, vector: list[float], top: int, law: str | None) -> list[VectorRow]:
        from azure.cosmos.exceptions import CosmosHttpResponseError

        q = (
            "SELECT TOP @top c.id, c.article_id, c.law, VectorDistance(c.embedding, @v) AS score "
            "FROM c " + ("WHERE c.law = @law " if law else "") + "ORDER BY VectorDistance(c.embedding, @v)"
        )
        params = [{"name": "@top", "value": int(top)}, {"name": "@v", "value": [float(x) for x in vector]}]
        kw: dict[str, Any] = {}
        if law:
            params.append({"name": "@law", "value": law})
            kw["partition_key"] = law  # one partition: cheaper than a cross-partition query
        else:
            kw["enable_cross_partition_query"] = True
        try:
            items = self.c_chunks.query_items(q, parameters=params, **kw)
            return [VectorRow(i["id"], i["article_id"], i["law"], float(i["score"])) for i in items]
        except CosmosHttpResponseError as e:
            raise StoreUnavailable(f"vector search failed ({e.status_code})") from e

    def chunk_ids(self, source: str) -> dict[str, str]:
        q = "SELECT c.id, c.law FROM c WHERE c.source = @s"
        items = self.c_chunks.query_items(q, parameters=[{"name": "@s", "value": source}], enable_cross_partition_query=True)
        return {i["id"]: i["law"] for i in items}

    def upsert_chunks(self, docs: Iterable[dict]) -> int:
        n = 0
        for d in docs:  # one at a time: the SDK paces each write against 429s; ~1,000 rows take a minute or two
            self.c_chunks.upsert_item(d)
            n += 1
        return n

    def delete_chunks(self, ids: dict[str, str]) -> int:
        for i, law in ids.items():
            self.c_chunks.delete_item(i, partition_key=law)
        return len(ids)

    # --- jobs and sources ---------------------------------------------------------------------

    def _read(self, container, item_id: str) -> dict | None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        try:
            return container.read_item(item_id, partition_key=item_id)
        except CosmosResourceNotFoundError:
            return None

    def get_job(self, job_id: str) -> dict | None:
        return self._read(self.c_jobs, job_id)

    def put_job(self, doc: dict) -> None:
        self.c_jobs.upsert_item(doc)

    def list_jobs(self) -> list[dict]:
        return list(self.c_jobs.query_items("SELECT * FROM c", enable_cross_partition_query=True))

    def get_source(self, source_id: str) -> dict | None:
        return self._read(self.c_src, source_id)

    def put_source(self, doc: dict) -> None:
        self.c_src.upsert_item(doc)

    # --- rate limits and telemetry ------------------------------------------------------------

    def incr(self, key: str, ttl: int) -> int:
        """Add one to a counter that expires ``ttl`` seconds after it was created (Cosmos TTL)."""
        from azure.cosmos.exceptions import CosmosHttpResponseError, CosmosResourceExistsError, CosmosResourceNotFoundError

        ops = [{"op": "incr", "path": "/count", "value": 1}]
        try:
            try:
                return int(self.c_rate.patch_item(key, partition_key=key, patch_operations=ops)["count"])
            except CosmosResourceNotFoundError:
                try:
                    self.c_rate.create_item({"id": key, "count": 1, "ttl": ttl})
                    return 1
                except CosmosResourceExistsError:  # another request created it first
                    return int(self.c_rate.patch_item(key, partition_key=key, patch_operations=ops)["count"])
        except CosmosHttpResponseError as e:
            raise StoreUnavailable(f"rate-limit counter failed ({e.status_code})") from e

    def add_telemetry(self, doc: dict) -> None:
        self.c_tel.create_item(doc)

    def telemetry_since(self, since_ts: float, days: list[str]) -> list[dict]:
        q = "SELECT c.kind, c.status, c.ms, c.mode, c.abstained, c.provider, c.ts FROM c WHERE ARRAY_CONTAINS(@days, c.day) AND c.ts >= @since"
        params = [{"name": "@days", "value": days}, {"name": "@since", "value": since_ts}]
        return list(self.c_tel.query_items(q, parameters=params, enable_cross_partition_query=True))
