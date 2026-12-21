"""Failure test 3: Cosmos throttling (429) is retried by the SDK, and no write is lost.

    python -m scripts.throttle_test            # against COSMOS_ENDPOINT, signed in with the Azure CLI

Runs against the real free-tier account after ingestion: the local emulator doesn't enforce
RU/s, so it can't throttle. The ``chunks`` container already sits at the 400 RU/s minimum (the
"lowered throughput"), and rewriting all ~585 chunks from 16 threads asks for far more than that.

1. **Without retries** (a connection policy with zero throttle retries): the burst gets 429s; the script counts them.
   This proves the account really throttles.
2. **With the ingestion settings** (up to 30 retries, honouring retry-after): the same burst
   finishes with zero errors, and every document is read back with its new ``throttle_test`` stamp.

Every write is an upsert of a document that is already there, with the same id and content plus
one stamp field, so the run changes nothing that the API reads. It costs time (a minute or two of
throttled writes), not money: throughput is provisioned, so RUs above 400/s are refused, never billed.
"""

from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from src.cloud.store import CHUNKS, RAG_DB, RETRY, credential_from_env

THREADS = 16


def client(retries: dict | None):
    """``None``: no throttle retries at all. (``retry_throttle_total=0`` would not do it: the SDK
    reads 0 as "not set" and keeps its default of 9 retries.)"""
    from azure.cosmos import CosmosClient, documents

    if retries is None:
        policy = documents.ConnectionPolicy()
        policy.RetryOptions = documents.RetryOptions(max_retry_attempt_count=0)
        retries = {"connection_policy": policy}
    c = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=credential_from_env(), **retries)
    return c.get_database_client(RAG_DB).get_container_client(CHUNKS)


def burst(container, docs: list[dict], stamp: str) -> tuple[int, int]:
    from azure.cosmos.exceptions import CosmosHttpResponseError

    throttled = failed = 0

    def write(d: dict) -> int:
        try:
            container.upsert_item({**d, "throttle_test": stamp})
            return 0
        except CosmosHttpResponseError as e:
            return 429 if e.status_code == 429 else 1

    with ThreadPoolExecutor(THREADS) as pool:
        for r in pool.map(write, docs):
            throttled += r == 429
            failed += r == 1
    return throttled, failed


def main() -> int:
    if ".documents.azure.com" not in os.environ.get("COSMOS_ENDPOINT", ""):
        print("Point COSMOS_ENDPOINT at the Azure account: the emulator never throttles.")
        return 1
    reader = client(RETRY["ingest"])
    docs = [{k: v for k, v in d.items() if not k.startswith("_")} for d in reader.query_items("SELECT * FROM c", enable_cross_partition_query=True)]
    print(f"{len(docs)} chunks; rewriting them from {THREADS} threads")

    t = time.time()
    throttled, failed = burst(client(None), docs, "no-retry")
    print(f"1. no retries:   {throttled} writes refused with 429, {failed} other errors ({time.time() - t:.0f} s)")

    t = time.time()
    stamp = f"retry-{int(t)}"
    throttled2, failed2 = burst(client(RETRY["ingest"]), docs, stamp)
    print(f"2. SDK retries:  {throttled2} writes lost to 429, {failed2} other errors ({time.time() - t:.0f} s)")

    q = "SELECT VALUE COUNT(1) FROM c WHERE c.throttle_test = @s"
    landed = list(reader.query_items(q, parameters=[{"name": "@s", "value": stamp}], enable_cross_partition_query=True))[0]
    print(f"   read back:    {landed}/{len(docs)} documents carry this run's stamp")
    ok = throttled > 0 and throttled2 == failed2 == 0 and landed == len(docs)
    print("PASS: throttling happened and was absorbed with no data loss" if ok else "FAIL (or no throttling seen: re-run, or raise THREADS)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
