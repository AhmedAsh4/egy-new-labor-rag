"""Request metrics in Cosmos (``ops/telemetry``), shown on the /stats page.

Stands in for Application Insights, which was dropped: its daily cap is approximate, so it
can't promise $0. One small document per API call, partitioned by UTC day and deleted by TTL
after 30 days, so the container stays a few MB at most.
"""

from __future__ import annotations

import logging
import statistics
import time
import uuid

logger = logging.getLogger(__name__)

TTL_S = 30 * 86400
STATS_CACHE_S = 60  # /stats is public: cache it so refreshing the page doesn't spend RUs


def day_of(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def record(store, kind: str, status: int, ms: float, **extra) -> None:
    """Best effort: telemetry must never break or slow down the answer."""
    now = time.time()
    doc = {"id": uuid.uuid4().hex, "day": day_of(now), "ts": now, "kind": kind, "status": status, "ms": round(ms), "ttl": TTL_S, **extra}
    try:
        store.add_telemetry(doc)
    except Exception as e:  # noqa: BLE001
        logger.warning("telemetry write failed: %s", e)


def _summary(rows: list[dict]) -> dict:
    asks = [r for r in rows if r.get("kind") == "ask"]
    ok = [r for r in asks if r.get("status") == 200]
    ms = sorted(r["ms"] for r in ok if isinstance(r.get("ms"), (int, float)))
    by_status: dict[str, int] = {}
    for r in asks:
        by_status[str(r.get("status"))] = by_status.get(str(r.get("status")), 0) + 1
    providers: dict[str, int] = {}
    for r in ok:
        if r.get("provider"):
            providers[r["provider"]] = providers.get(r["provider"], 0) + 1
    return {
        "questions": len(asks),
        "answered": len(ok),
        "abstained": sum(bool(r.get("abstained")) for r in ok),
        "busy": by_status.get("503", 0),
        "rate_limited": by_status.get("429", 0),
        "searches": sum(r.get("kind") == "search" for r in rows),
        "latency_ms_p50": round(statistics.median(ms)) if ms else None,
        "latency_ms_p95": ms[min(len(ms) - 1, int(0.95 * len(ms)))] if ms else None,
        "by_status": by_status,
        "providers": providers,
    }


_cache: dict = {}


def stats(store, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    if _cache.get("at", 0) > now - STATS_CACHE_S:
        return _cache["value"]
    days = [day_of(now - i * 86400) for i in range(8)]
    rows = store.telemetry_since(now - 7 * 86400, days)
    value = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "last_24h": _summary([r for r in rows if r["ts"] >= now - 86400]),
        "last_7d": _summary(rows),
    }
    _cache.update(at=now, value=value)
    return value
