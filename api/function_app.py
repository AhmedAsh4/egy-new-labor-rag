"""Azure Functions entry point for the Static Web App's managed API (Python v2 programming model).

Why managed functions: they come free with the SWA Free plan, which stops serving at its limits
instead of billing. A standalone Function App would need a Storage account, and both are banned
by the $0 policy. Consequences: HTTP triggers only, no managed identity, 45 s per request.

The deploy workflow stages this file with ``src/``, the chunk files and the e5 model into one
folder (scripts/package_api.py); running from the repo also works, for ``func start`` and tests.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if not (HERE / "src").is_dir():  # running from the repository, not the staged package
    sys.path.insert(0, str(HERE.parent))

import azure.functions as func  # noqa: E402

from src.cloud.search import CloudRetriever  # noqa: E402
from src.cloud.service import Service  # noqa: E402
from src.cloud.store import CosmosStore, StoreUnavailable  # noqa: E402

# Anonymous: the site is a public demo; abuse is handled by the per-IP and daily limits in Cosmos.
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

_service: Service | None = None


def service() -> Service:
    """Built on first use and kept while the worker stays warm."""
    global _service
    if _service is None:
        try:
            store = CosmosStore.from_env("api")
        except StoreUnavailable as e:
            logging.error("Cosmos is not configured: %s", e)
            store = None
        staged = (HERE / "data").is_dir()
        data_dir = HERE / "data" if staged else HERE.parent / "data/files"
        retriever = CloudRetriever.from_env(store, data_dir, HERE / "model")
        _service = Service(store, retriever)
    return _service


def _respond(result) -> func.HttpResponse:
    status, payload, headers = result
    return func.HttpResponse(
        json.dumps(payload, ensure_ascii=False),
        status_code=status,
        mimetype="application/json",
        charset="utf-8",
        headers={"Cache-Control": "no-store", **headers},
    )


def _body(req: func.HttpRequest):
    try:
        return req.get_json()
    except ValueError:
        return None


@app.route(route="ask", methods=["POST"])
def ask(req: func.HttpRequest) -> func.HttpResponse:
    return _respond(service().ask(_body(req), dict(req.headers)))


@app.route(route="search", methods=["POST"])
def search(req: func.HttpRequest) -> func.HttpResponse:
    return _respond(service().search(_body(req), dict(req.headers)))


@app.route(route="stats", methods=["GET"])
def stats(req: func.HttpRequest) -> func.HttpResponse:
    return _respond(service().stats())


@app.route(route="health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    return _respond(service().health())
