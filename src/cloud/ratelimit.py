"""Abuse protection: counters in Cosmos (``ops/ratelimit``) that expire by TTL.

Two limits guard the free LLM quota:

* per visitor: :data:`ASK_PER_HOUR` questions an hour (searches get :data:`SEARCH_PER_HOUR`);
* for everyone together: :data:`ASK_PER_DAY` questions a day, so a crowd or a botnet can't
  spend the whole day's free LLM quota (and a busy day just shows "try tomorrow").

No raw IP is stored: the key is a hash of the IP with a salt that changes every day.
Each check is one Cosmos patch (a few RU), well inside the 600 RU/s that ``ops`` shares.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass

ASK_PER_HOUR = int(os.environ.get("ASK_PER_HOUR", "10"))
SEARCH_PER_HOUR = int(os.environ.get("SEARCH_PER_HOUR", "60"))
ASK_PER_DAY = int(os.environ.get("ASK_PER_DAY", "300"))


@dataclass
class Verdict:
    allowed: bool
    reason: str = ""  # "visitor" or "global" when refused
    retry_after: int = 0  # seconds


def client_ip(headers: dict) -> str:
    """The visitor's address as SWA forwards it: the first X-Forwarded-For entry, without a port."""
    h = {k.lower(): v for k, v in headers.items()}
    raw = (h.get("x-forwarded-for") or h.get("x-client-ip") or "").split(",")[0].strip()
    if raw.startswith("["):  # [v6]:port
        return raw[1 : raw.find("]")] if "]" in raw else raw
    if raw.count(":") == 1:  # v4:port
        return raw.split(":")[0]
    return raw or "unknown"


def _key(kind: str, ip: str, now: float) -> str:
    day = time.strftime("%Y%m%d", time.gmtime(now))
    hour = int(now // 3600)
    salt = os.environ.get("RATE_SALT", "")
    return f"{kind}-" + hashlib.sha256(f"{salt}|{day}|{hour}|{ip}".encode()).hexdigest()[:32]


def check(store, ip: str, kind: str = "ask", now: float | None = None) -> Verdict:
    now = time.time() if now is None else now
    per_hour = ASK_PER_HOUR if kind == "ask" else SEARCH_PER_HOUR
    to_next_hour = 3600 - int(now % 3600)
    if store.incr(_key(kind, ip, now), ttl=3600) > per_hour:
        return Verdict(False, "visitor", to_next_hour)
    if kind == "ask":
        day = time.strftime("%Y%m%d", time.gmtime(now))
        if store.incr(f"day-{day}", ttl=2 * 86400) > ASK_PER_DAY:
            return Verdict(False, "global", 86400 - int(now % 86400))
    return Verdict(True)
