import pytest

pytest.importorskip("fastapi")
pytest.importorskip("langgraph")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from src.api import MAPPING_FILE, MAX_HISTORY_MESSAGES, create_app  # noqa: E402
from src.llm import LLMNotConfigured  # noqa: E402
from src.rag import LaborRAG  # noqa: E402
from tests.conftest import CHUNKS  # noqa: E402
from tests.fake_llm import ScriptedChatModel, tool_call  # noqa: E402
from tests.fakes import FakeEmbedder  # noqa: E402


def client(rag, responses=None, factory=None):
    model = ScriptedChatModel(responses=responses or [], seen=[])
    app = create_app(rag=rag, model_factory=factory or (lambda: model), mapping=None)
    return TestClient(app)


def test_ask_returns_the_frontend_contract_plus_citations(rag):
    responses = [
        tool_call("search_law", {"query": rag.articles["124"].content}),
        "Annual leave is 15 days [Article 124].",
    ]
    r = client(rag, responses).post("/ask", json={"query": "How many leave days?"})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "Annual leave is 15 days [Article 124]."
    assert body["related_questions"] == []  # dropped: no second LLM call
    assert body["grounded"] is True
    assert body["citations"][0]["id"] == "124" and body["citations"][0]["law"] == "14/2025"
    assert body["citations"][0]["label_ar"]


def test_ungrounded_answer_has_no_citations(rag):
    r = client(rag, ["no cite", "still no cite"]).post("/ask", json={"query": "leave?"})
    assert r.status_code == 200
    assert r.json()["grounded"] is False and r.json()["related_questions"] == [] and r.json()["citations"] == []


def test_history_is_accepted(rag):
    responses = [tool_call("search_law", {"query": "leave"}), "none", "none"]
    r = client(rag, responses).post(
        "/ask", json={"query": "and after 10 years?", "history": [{"role": "user", "content": "leave?"}, {"role": "assistant", "content": "15"}]}
    )
    assert r.status_code == 200


@pytest.mark.parametrize(
    "payload",
    [
        {"query": ""},
        {"query": "   "},
        {"query": "x" * 2001},
        {"query": "q", "history": [{"role": "user", "content": "a"}] * (MAX_HISTORY_MESSAGES + 1)},
        {"query": "q", "history": [{"role": "system", "content": "a"}]},
        {"query": "q", "history": [{"role": "user", "content": "a" * 3500}, {"role": "assistant", "content": "a" * 3500}]},
    ],
)
def test_bad_requests_are_rejected(rag, payload):
    assert client(rag).post("/ask", json=payload).status_code == 422


def test_no_index_is_503(tmp_path):
    rag = LaborRAG(CHUNKS, tmp_path / "none.npz", embedder=FakeEmbedder(), backend="semantic")
    r = client(rag).post("/ask", json={"query": "leave?"})
    assert r.status_code == 503 and "index" in r.json()["detail"]


def test_no_llm_key_is_503(rag):
    def factory():
        raise LLMNotConfigured("Set LLM_API_KEY")

    r = client(rag, factory=factory).post("/ask", json={"query": "leave?"})
    assert r.status_code == 503 and "LLM_API_KEY" in r.json()["detail"]


def test_upstream_errors_are_502_without_details(rag):
    r = client(rag, [RuntimeError("secret upstream detail")]).post("/ask", json={"query": "leave?"})
    assert r.status_code == 502 and "secret" not in r.text


def test_busy_is_429(rag):
    import src.api as api

    c = client(rag)
    app = c.app
    # take both slots by hand: the endpoint must refuse rather than queue
    sem = next(
        cell.cell_contents
        for route in app.routes
        if getattr(route, "path", "") == "/ask"
        for cell in (route.endpoint.__closure__ or ())
        if type(cell.cell_contents).__name__ == "BoundedSemaphore"
    )
    for _ in range(api.MAX_CONCURRENT):
        sem.acquire()
    try:
        assert c.post("/ask", json={"query": "leave?"}).status_code == 429
    finally:
        for _ in range(api.MAX_CONCURRENT):
            sem.release()


def test_health(rag, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    body = client(rag).get("/health").json()
    assert body == {
        "status": "healthy",
        "index_ready": True,
        "search": "hybrid",
        "laws": ["14/2025"],
        "mapping_ready": MAPPING_FILE.exists(),  # the committed article_map.json is loaded
        "llm_configured": False,
    }


def test_cors_allows_the_site_and_dev_servers_only(rag, monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    c = client(rag)
    for origin in ("https://rag.ahmedashraaff.dev", "http://localhost:5173"):
        r = c.options("/ask", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
        assert r.headers.get("access-control-allow-origin") == origin
    r = c.options("/ask", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers


def test_llm_key_from_compose_secret_file(tmp_path, monkeypatch):
    from src.llm import LLMSettings, api_key_from_env

    for name in ("LLM_API_KEY", "GROQ_API_KEY", "LLM_API_KEY_FILE"):
        monkeypatch.delenv(name, raising=False)
    secret = tmp_path / "groq_api_key"
    secret.write_text("gsk_test\n")
    monkeypatch.setenv("GROQ_API_KEY_FILE", str(secret))
    assert api_key_from_env() == "gsk_test"
    assert LLMSettings.from_env().api_key == "gsk_test"
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    assert api_key_from_env() == "from-env"  # an explicit variable wins
