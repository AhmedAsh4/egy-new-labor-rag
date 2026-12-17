"""Chat model for the agent and the article mapping: any OpenAI-compatible endpoint.

Defaults to Groq's free tier serving ``openai/gpt-oss-120b``. Settings come from
the environment:

* ``LLM_BASE_URL`` (default ``https://api.groq.com/openai/v1``)
* ``LLM_MODEL`` (default ``openai/gpt-oss-120b``)
* ``LLM_API_KEY``, or ``GROQ_API_KEY``
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-120b"


class LLMNotConfigured(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMSettings:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api_key: str = ""
    temperature: float = 0.0
    timeout_s: float = 60.0
    max_retries: int = 1
    reasoning_effort: str | None = None  # "low" / "medium" / "high" for reasoning models such as gpt-oss

    @classmethod
    def from_env(cls) -> "LLMSettings":
        return cls(
            base_url=os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL,
            model=os.environ.get("LLM_MODEL") or DEFAULT_MODEL,
            api_key=os.environ.get("LLM_API_KEY") or os.environ.get("GROQ_API_KEY") or "",
        )


def make_chat_model(settings: LLMSettings | None = None):
    """Build the LangChain chat model. Raises LLMNotConfigured without an API key."""
    settings = settings or LLMSettings.from_env()
    if not settings.api_key:
        raise LLMNotConfigured("Set LLM_API_KEY (or GROQ_API_KEY) to enable answers.")
    from langchain_openai import ChatOpenAI  # imported lazily: heavy, and unused in offline tests

    extra = {"reasoning_effort": settings.reasoning_effort} if settings.reasoning_effort else {}
    return ChatOpenAI(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        temperature=settings.temperature,
        timeout=settings.timeout_s,
        max_retries=settings.max_retries,
        **extra,
    )
