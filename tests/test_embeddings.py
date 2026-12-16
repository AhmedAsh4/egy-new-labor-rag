from unittest.mock import MagicMock

import numpy as np
import pytest
import requests

from src.embeddings import DIMENSIONS, CloudflareEmbedder, EmbeddingError, MissingCredentials


def response(status=200, n=1, success=True, dims=DIMENSIONS):
    r = MagicMock()
    r.status_code = status
    r.text = "error body"
    r.json.return_value = {"success": success, "errors": [] if success else ["bad"], "result": {"shape": [n, dims], "data": [[0.1] * dims] * n}}
    return r


def embedder(session, **kw):
    return CloudflareEmbedder(account_id="acct", api_token="tok", session=session, **kw)


def test_requires_credentials(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    with pytest.raises(MissingCredentials):
        CloudflareEmbedder()


def test_reads_credentials_from_env(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct-env")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "tok-env")
    e = CloudflareEmbedder(session=MagicMock())
    assert "acct-env" in e.url and e.api_token == "tok-env"


def test_sends_bge_m3_request_and_batches():
    session = MagicMock()
    session.post.side_effect = lambda url, headers, json, timeout: response(n=len(json["text"]))
    vecs = embedder(session, batch_size=2).embed(["a", "b", "c"])
    assert vecs.shape == (3, DIMENSIONS) and vecs.dtype == np.float32
    assert session.post.call_count == 2
    url = session.post.call_args_list[0].args[0]
    kwargs = session.post.call_args_list[0].kwargs
    assert url == "https://api.cloudflare.com/client/v4/accounts/acct/ai/run/@cf/baai/bge-m3"
    assert kwargs["headers"]["Authorization"] == "Bearer tok"
    assert kwargs["json"] == {"text": ["a", "b"]}


@pytest.mark.parametrize(
    "resp",
    [response(status=401), response(success=False), response(dims=3)],
)
def test_raises_on_bad_responses(resp):
    session = MagicMock()
    session.post.return_value = resp
    with pytest.raises(EmbeddingError):
        embedder(session).embed(["a"])


def test_wraps_network_errors():
    session = MagicMock()
    session.post.side_effect = requests.ConnectionError("down")
    with pytest.raises(EmbeddingError):
        embedder(session).embed(["a"])


def test_empty_input_makes_no_call():
    session = MagicMock()
    assert embedder(session).embed([]).shape == (0, DIMENSIONS)
    session.post.assert_not_called()
