"""The Azure $0 deployment: Static Web Apps managed functions + Cosmos DB free tier.

* :mod:`src.cloud.store`: Cosmos DB access (and an in-memory twin for tests and local runs);
* :mod:`src.cloud.search`: hybrid retrieval (bundled BM25 + Cosmos vector search, fused by RRF);
* :mod:`src.cloud.llm`: the LLM provider interface (Gemini first, Groq as the fallback);
* :mod:`src.cloud.ratelimit`, :mod:`src.cloud.telemetry`: abuse protection and the /stats page;
* :mod:`src.cloud.service`: the HTTP handlers, free of any Azure Functions types so they test offline.

``api/function_app.py`` wires the handlers to HTTP routes; ``scripts/ingest`` fills Cosmos.
"""
