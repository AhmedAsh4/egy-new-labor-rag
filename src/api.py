"""FastAPI service for the labour-law assistant.

``POST /ask`` keeps the contract the frontend uses: ``{"query": "..."}`` in,
``{"answer": "...", "related_questions": []}`` out (related questions are
not generated, to save an LLM call; the key stays so the UI keeps working). It adds optional
``history`` (earlier turns) and returns ``citations`` and ``grounded`` too.
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any, Callable, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from src.llm import LLMNotConfigured, api_key_from_env, make_chat_model
from src.mapping import Mapping
from src.rag import IndexNotReady, LaborRAG

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

MAX_QUERY_CHARS = 2000
MAX_HISTORY_MESSAGES = 6
MAX_HISTORY_CHARS = 6000
MAX_CONCURRENT = 2  # complete /ask pipelines at once; sized for a ~1 GB VM
MAPPING_FILE = Path("data/files/article_map.json")
DEFAULT_ORIGINS = "https://rag.ahmedashraaff.dev,http://localhost:5173,http://localhost:4173"


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_QUERY_CHARS * 2)


class AskRequest(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)
    history: list[Turn] = Field(default_factory=list, max_length=MAX_HISTORY_MESSAGES)

    @field_validator("query")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("query is blank")
        return v.strip()

    @field_validator("history")
    @classmethod
    def bounded(cls, v: list[Turn]) -> list[Turn]:
        if sum(len(t.content) for t in v) > MAX_HISTORY_CHARS:
            raise ValueError(f"history is longer than {MAX_HISTORY_CHARS} characters")
        return v


class Citation(BaseModel):
    id: str
    law: str
    label_ar: str
    label_en: str


class AskResponse(BaseModel):
    answer: str
    related_questions: list[str] = Field(default_factory=list)  # always empty for now
    citations: list[Citation]
    grounded: bool
    abstained: bool = False  # the law does not seem to cover the question (src/abstain.py)


def load_mapping(path: Path = MAPPING_FILE) -> Mapping | None:
    return Mapping.from_json(path.read_text(encoding="utf-8")) if path.exists() else None


def create_app(
    rag: LaborRAG | None = None,
    model_factory: Callable[[], Any] = make_chat_model,
    mapping: Mapping | None = None,
) -> FastAPI:
    from src.agent import build_graph, make_tools, run_agent

    if rag is None:
        from src.query_rewrite import rewriter_from_env

        if os.environ.get("RETRIEVAL_URL"):  # the Compose stack: search runs in the retrieval container
            from src.remote_rag import RemoteRAG

            rag = RemoteRAG(os.environ["RETRIEVAL_URL"], rewriter=rewriter_from_env())
        else:
            rag = LaborRAG(rewriter=rewriter_from_env())
    mapping = mapping if mapping is not None else load_mapping()
    tools = make_tools(rag, mapping)
    state: dict[str, Any] = {}
    lock = threading.Lock()
    slots = threading.BoundedSemaphore(MAX_CONCURRENT)

    def agent_parts() -> tuple[Any, Any]:
        with lock:
            if "graph" not in state:
                model = model_factory()  # raises LLMNotConfigured without a key
                state["model"] = model
                state["graph"] = build_graph(model, tools)
        return state["model"], state["graph"]

    app = FastAPI(title="Egyptian Labor Law Assistant API")
    origins = [o.strip() for o in (os.environ.get("ALLOWED_ORIGINS") or DEFAULT_ORIGINS).split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    @app.post("/ask", response_model=AskResponse)
    def ask(req: AskRequest) -> AskResponse:  # sync: FastAPI runs it in a worker thread
        if not slots.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="The assistant is busy; try again in a moment.")
        try:
            if not rag.ready:
                raise IndexNotReady("The vector index has not been built yet.")
            _, graph = agent_parts()
            result = run_agent(graph, req.query, [t.model_dump() for t in req.history])
            citations = [
                Citation(id=a.id, law=a.law, label_ar=a.label_ar, label_en=a.label_en)
                for a in (rag.get(i) for i in result.citations)
                if a is not None
            ]
            return AskResponse(answer=result.answer, related_questions=[], citations=citations, grounded=result.grounded, abstained=result.abstained)
        except (IndexNotReady, LLMNotConfigured) as e:
            raise HTTPException(status_code=503, detail=str(e))
        except HTTPException:
            raise
        except Exception:
            logger.exception("Error answering query")
            raise HTTPException(status_code=502, detail="The assistant could not answer right now; try again.")
        finally:
            slots.release()

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "healthy",
            "index_ready": rag.ready,
            "search": rag.backend,
            "laws": rag.laws,
            "mapping_ready": mapping is not None,
            "llm_configured": bool(api_key_from_env()),
        }

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.api:app", host="0.0.0.0", port=8000)
