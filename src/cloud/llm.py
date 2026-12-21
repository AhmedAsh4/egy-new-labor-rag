"""The LLM behind one small interface, picked by config: Gemini first, Groq as the fallback.

Both speak the OpenAI chat-completions API, so one plain-HTTPS client covers them (no
LangChain or vendor SDK in the function package: it has to stay small for the 250 MB SWA Free
limit). GitHub Models, named in the original spec, was retired on 30 Jul 2026.

Settings (SWA app settings in production, ``.env`` locally):

* ``LLM_PROVIDER`` (default ``gemini``) and ``LLM_FALLBACK`` (default ``groq``; empty for none);
* ``GEMINI_API_KEY``, ``GROQ_API_KEY``; a provider without a key is skipped;
* ``GEMINI_MODEL``, ``GROQ_MODEL`` to override the default models.

A 429, a timeout, a 5xx or a dropped connection makes the provider "busy": the next one is
tried, and when all are busy the API answers with the "demo is busy" message (failure test 2).
Every call is capped at :data:`MAX_TOKENS` output tokens and :data:`TIMEOUT_S` seconds, so two
attempts fit SWA's 45-second limit on a request.
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

MAX_TOKENS = 600
TIMEOUT_S = 18.0


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    model: str
    key_env: str
    extra: dict = field(default_factory=dict)  # provider-specific body fields


PROVIDERS = {
    # Thinking off: on the free tier every thinking token spends quota and time, and the answer is a short summary of retrieved articles.
    "gemini": Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash", "GEMINI_API_KEY", {"reasoning_effort": "none"}),
    "groq": Provider("groq", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b", "GROQ_API_KEY", {"reasoning_effort": "low"}),
}


class LLMNotConfigured(RuntimeError):
    pass


class LLMBusy(RuntimeError):
    """Every configured provider was rate-limited, timed out or failed on its side."""


class LLMError(RuntimeError):
    """The provider rejected the request (a 4xx other than 429): a bug or a bad key, not load."""


# (url, headers, body, timeout) -> (status, parsed JSON). Swapped out in tests.
Transport = Callable[[str, dict, dict, float], tuple[int, dict]]


def urllib_transport(url: str, headers: dict, body: dict, timeout: float) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode("utf-8"))
        except ValueError:
            payload = {}
        return e.code, payload


@dataclass
class Reply:
    text: str
    provider: str
    model: str


def chain_from_env(env: dict | None = None) -> list[tuple[Provider, str]]:
    """Providers to try, in order, each with its key; providers without a key are left out."""
    env = os.environ if env is None else env
    names = [env.get("LLM_PROVIDER", "gemini"), env.get("LLM_FALLBACK", "groq")]
    out: list[tuple[Provider, str]] = []
    for n in names:
        n = (n or "").strip().lower()
        if not n or n in {p.name for p, _ in out}:
            continue
        if n not in PROVIDERS:
            raise LLMNotConfigured(f"Unknown LLM provider {n!r}; choose one of {sorted(PROVIDERS)}")
        p = PROVIDERS[n]
        model = env.get(f"{n.upper()}_MODEL") or p.model
        key = (env.get(p.key_env) or "").strip()
        if key:
            out.append((Provider(p.name, p.base_url, model, p.key_env, p.extra), key))
    return out


def complete(messages: list[dict], chain: list[tuple[Provider, str]] | None = None, transport: Transport = urllib_transport, max_tokens: int = MAX_TOKENS, timeout: float = TIMEOUT_S) -> Reply:
    chain = chain_from_env() if chain is None else chain
    if not chain:
        raise LLMNotConfigured("Set GEMINI_API_KEY or GROQ_API_KEY to enable answers.")
    busy: list[str] = []
    for provider, key in chain:
        body = {"model": provider.model, "messages": messages, "max_tokens": max_tokens, "temperature": 0, **provider.extra}
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        try:
            status, data = transport(f"{provider.base_url}/chat/completions", headers, body, timeout)
        except (TimeoutError, socket.timeout, urllib.error.URLError, ConnectionError, OSError) as e:
            busy.append(f"{provider.name}: {type(e).__name__}")
            continue
        if status == 429 or status >= 500:
            busy.append(f"{provider.name}: HTTP {status}")
            continue
        if status >= 400:
            raise LLMError(f"{provider.name} rejected the request: HTTP {status}")
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            busy.append(f"{provider.name}: malformed reply")
            continue
        if not text.strip():
            busy.append(f"{provider.name}: empty reply")
            continue
        return Reply(text.strip(), provider.name, provider.model)
    raise LLMBusy("; ".join(busy))
