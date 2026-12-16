"""Retrieval-augmented answers over Egyptian labour law.

Retrieval: the query is embedded with bge-m3 on Cloudflare Workers AI and
matched against a NumPy index of the law's articles (see src/vector_index.py).

Generation: any OpenAI-compatible chat-completions endpoint, configured with
``LLM_URL``, ``LLM_API_KEY`` and ``LLM_MODEL``. Choosing the free generation
provider is a separate step; nothing here depends on a specific vendor.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

import requests
from dotenv import load_dotenv

from src.corpus import LAW_ID, Article, load_chunks
from src.embeddings import CloudflareEmbedder, Embedder
from src.vector_index import VectorIndex, corpus_fingerprint

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_CHUNKS = Path("data/files/chunks.json")
DEFAULT_INDEX = Path("data/files/index.npz")
TOP_K = 5
LLM_TIMEOUT_S = 90
# Article 1 (definitions) and article 2 (year = 365 days, month = 30 days) apply to every answer.
REFERENCE_IDS = ("1", "2")


class IndexNotReady(RuntimeError):
    """The vector index has not been built yet (see scripts/build_index.py)."""


@dataclass
class Retrieved:
    article: Article
    score: float


class LaborRAG:
    def __init__(
        self,
        chunks_file: str | Path = DEFAULT_CHUNKS,
        index_file: str | Path = DEFAULT_INDEX,
        embedder: Embedder | None = None,
        top_k: int = TOP_K,
    ) -> None:
        self.articles = {a.id: a for a in load_chunks(chunks_file)}
        self.top_k = top_k
        self._embedder = embedder
        self.index: VectorIndex | None = None
        index_file = Path(index_file)
        if index_file.exists():
            self.index = VectorIndex.load(index_file)
            self._check_index(list(self.articles.values()))
            logger.info("Loaded %d vectors (%s) and %d articles.", len(self.index), self.index.model, len(self.articles))
        else:
            logger.warning("No vector index at %s; run `python -m scripts.build_index` once Cloudflare keys exist.", index_file)

    def _check_index(self, articles: list[Article]) -> None:
        assert self.index is not None
        expected = corpus_fingerprint([a.embedding_text for a in articles])
        if self.index.fingerprint != expected:
            raise ValueError("index.npz was built from different chunks; rebuild it with scripts/build_index.py")

    @property
    def ready(self) -> bool:
        return self.index is not None

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = CloudflareEmbedder()
        return self._embedder

    def retrieve(self, query: str, k: int | None = None, law: str | None = LAW_ID) -> list[Retrieved]:
        if self.index is None:
            raise IndexNotReady("The vector index has not been built yet.")
        vector = self.embedder.embed([query])[0]
        hits = self.index.search(vector, k or self.top_k, law=law)
        return [Retrieved(self.articles[h.id], h.score) for h in hits if h.id in self.articles]

    def build_prompt(self, user_query: str, retrieved: list[Retrieved]) -> str:
        reference = "\n\n".join(
            f"[{self.articles[i].label_en}]:\n{self.articles[i].content}" for i in REFERENCE_IDS if i in self.articles
        )
        context = "\n\n".join(f"[{r.article.label_en}] ({r.article.label_ar}):\n{r.article.content}" for r in retrieved)
        return f"""### ROLE
You are an expert legal assistant for Egyptian Labour Law No. 14 of 2025.
Answer the user's query strictly from the provided articles.

### REFERENCE DEFINITIONS
{reference}

### RELEVANT ARTICLES
{context}

### USER QUERY
{user_query}

### INSTRUCTIONS
1. Use the reference definitions to interpret legal terms.
2. Answer using only the relevant articles above.
3. Use short sections and bullet points where they help.
4. Cite the article after every claim, e.g. [Article 124]; for enactment articles, [Enactment article 4]. In Arabic answers, cite in Arabic, e.g. [مادة ١٢٤].
5. Answer in the language of the query.
6. If the articles do not contain the answer, say so in the language of the query. Do not invent rules.
7. Give legal information, not legal advice.

### ANSWER
"""

    def call_llm(self, prompt: str, temperature: float = 0.0, max_tokens: int | None = None) -> str:
        url = os.environ.get("LLM_URL")
        model = os.environ.get("LLM_MODEL")
        if not url or not model:
            raise RuntimeError("Set LLM_URL and LLM_MODEL (and LLM_API_KEY) for answer generation.")
        payload: dict = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": temperature}
        if max_tokens:
            payload["max_tokens"] = max_tokens
        res = requests.post(
            url,
            headers={"Authorization": f"Bearer {os.environ.get('LLM_API_KEY', '')}"},
            json=payload,
            timeout=LLM_TIMEOUT_S,
        )
        if res.status_code != 200:
            raise RuntimeError(f"LLM API failed: {res.status_code} - {res.text[:300]}")
        return res.json()["choices"][0]["message"]["content"]

    def run_query(self, query: str) -> str:
        retrieved = self.retrieve(query)
        if not retrieved:
            return ""
        return self.call_llm(self.build_prompt(query, retrieved))

    def generate_related_questions(self, original_query: str, answer: str) -> list[str]:
        arabic = sum(1 for c in original_query if "\u0600" <= c <= "\u06ff")
        letters = sum(1 for c in original_query if c.isalpha())
        language = "Arabic" if letters and arabic / letters > 0.5 else "English"
        prompt = f"""Based on this Egyptian Labour Law query and answer, write exactly 3 short follow-up questions (under 15 words each) in {language}, one per line, without numbering.

Query: {original_query}
Answer summary: {answer[:400]}...

Questions:"""
        try:
            text = self.call_llm(prompt, temperature=0.7, max_tokens=200)
        except Exception as e:  # related questions are optional
            logger.warning("Related questions failed: %s", e)
            return []
        questions = [re.sub(r"^[\d.\-)\s]+", "", q).strip() for q in text.strip().split("\n")]
        return [q for q in questions if len(q) > 10][:3]
