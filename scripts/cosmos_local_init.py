"""Create the Cosmos DB layout in the local emulator (Docker: compose profile ``cosmos``).

    docker compose --profile cosmos up -d cosmos
    docker compose --profile cosmos run --rm cosmos-init
    docker compose --profile cosmos run --rm ingest-local

The same layout as the Azure account (src/cloud/store.py), so the API and the ingestion
can be tried end to end on a laptop at no cost:

* ``rag`` / ``chunks``: 400 RU/s, partition key /law, vector index on /embedding (384, cosine);
* ``ops`` (600 RU/s shared): jobs, ratelimit (TTL), telemetry (TTL), sources.

In Azure the layout comes from Ahmed's Bicep, never from this script: it refuses any endpoint
on documents.azure.com, because one container created with its own throughput there would
push the account past the free 1000 RU/s.
"""

from __future__ import annotations

import os
import sys
from urllib.parse import urlparse

from src.cloud.store import CHUNKS, JOBS, OPS_DB, RAG_DB, RATELIMIT, SOURCES, TELEMETRY

DIMENSIONS = 384

VECTOR_POLICY = {"vectorEmbeddings": [{"path": "/embedding", "dataType": "float32", "distanceFunction": "cosine", "dimensions": DIMENSIONS}]}
CHUNK_INDEXING = {
    "indexingMode": "consistent",
    "includedPaths": [{"path": "/*"}],
    # Vectors and text are never filtered on: leaving them out of the range index saves RU on every write.
    "excludedPaths": [{"path": "/embedding/*"}, {"path": "/text/?"}, {"path": '/"_etag"/?'}],
    # Azure gets quantizedFlat (Bicep checklist: best recall under ~50k vectors). The vNext emulator
    # only accepts diskANN ("only 'diskANN' type is currently supported"), so locally it is diskANN.
    "vectorIndexes": [{"path": "/embedding", "type": os.environ.get("COSMOS_VECTOR_INDEX", "diskANN")}],
}
OPS_CONTAINERS = [(JOBS, "/id", None), (RATELIMIT, "/id", -1), (TELEMETRY, "/day", -1), (SOURCES, "/id", None)]


def is_emulator(endpoint: str) -> bool:
    host = urlparse(endpoint).hostname or ""
    return not host.endswith(".documents.azure.com") and (host in ("localhost", "127.0.0.1", "cosmos") or os.environ.get("COSMOS_EMULATOR") == "1")


def main() -> int:
    from azure.cosmos import CosmosClient, PartitionKey

    endpoint = os.environ.get("COSMOS_ENDPOINT", "")
    if not is_emulator(endpoint):
        print(f"Refusing: {endpoint or '(no COSMOS_ENDPOINT)'} is not the local emulator. In Azure, Bicep creates the containers.")
        return 1
    if not os.environ.get("COSMOS_KEY"):
        print("Set COSMOS_EMULATOR_KEY in .env to the emulator's documented key.")
        return 1
    client = CosmosClient(endpoint, credential=os.environ["COSMOS_KEY"])
    rag = client.create_database_if_not_exists(RAG_DB)
    rag.create_container_if_not_exists(
        CHUNKS, PartitionKey("/law"), indexing_policy=CHUNK_INDEXING, vector_embedding_policy=VECTOR_POLICY, offer_throughput=400
    )
    ops = client.create_database_if_not_exists(OPS_DB, offer_throughput=600)
    for name, pk, ttl in OPS_CONTAINERS:
        kw = {"default_ttl": ttl} if ttl is not None else {}  # -1: TTL on, each document sets its own
        ops.create_container_if_not_exists(name, PartitionKey(pk), **kw)
    print(f"Created {RAG_DB}/{CHUNKS} (400 RU/s, vector index) and {OPS_DB} (600 RU/s shared): {', '.join(n for n, _, _ in OPS_CONTAINERS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
