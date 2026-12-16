"""LangGraph agent that answers labour-law questions with cited articles.

The graph and tools are imported lazily, so ``src.agent.citations`` works
without LangGraph installed.
"""

from .citations import extract_citations

_LAZY = {
    "AgentAnswer": "graph",
    "build_graph": "graph",
    "related_questions": "graph",
    "run_agent": "graph",
    "make_tools": "tools",
}


def __getattr__(name: str):
    if name in _LAZY:
        from importlib import import_module

        return getattr(import_module(f".{_LAZY[name]}", __name__), name)
    raise AttributeError(name)


__all__ = ["AgentAnswer", "build_graph", "extract_citations", "make_tools", "related_questions", "run_agent"]
