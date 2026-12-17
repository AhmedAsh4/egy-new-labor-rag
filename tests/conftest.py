from pathlib import Path

import pytest

from scripts.build_index import build
from tests.fakes import FakeEmbedder

ROOT = Path(__file__).resolve().parent.parent
CHUNKS = ROOT / "data/files/chunks.json"


@pytest.fixture(scope="session")
def new_law_index(tmp_path_factory):
    """Index of Law 14/2025 built with the offline FakeEmbedder."""
    path = tmp_path_factory.mktemp("idx") / "index.npz"
    build(CHUNKS, path, FakeEmbedder())
    return path


@pytest.fixture
def rag(new_law_index):
    from src.rag import LaborRAG

    return LaborRAG(CHUNKS, new_law_index, embedder=FakeEmbedder())
