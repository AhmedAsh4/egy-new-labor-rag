"""The API's own Entra token class, and the model pruning that keeps the app under 250 MB."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from src.cloud.aad import ClientSecretToken


def test_client_secret_token_requests_and_caches():
    calls = []

    def post(url, form):
        calls.append((url, form))
        return {"access_token": f"t{len(calls)}", "expires_in": 3600}

    cred = ClientSecretToken("tenant-1", "client-1", "s3cret", post=post)
    a = cred.get_token("https://acct.documents.azure.com/.default")
    b = cred.get_token("https://acct.documents.azure.com/.default")
    assert a.token == b.token == "t1" and len(calls) == 1
    url, form = calls[0]
    assert url == "https://login.microsoftonline.com/tenant-1/oauth2/v2.0/token"
    assert form["grant_type"] == "client_credentials" and form["scope"] == "https://acct.documents.azure.com/.default"
    assert "s3cret" not in repr(cred)


def test_client_secret_token_refreshes_before_expiry():
    n = iter(range(10))
    cred = ClientSecretToken("t", "c", "s", post=lambda u, f: {"access_token": str(next(n)), "expires_in": 60})
    assert cred.get_token("x").token == "0"
    assert cred.get_token("x").token == "1"  # 60 s left is inside the 5-minute refresh margin


MODEL = os.environ.get("E5_MODEL_DIR")


@pytest.mark.skipif(not MODEL or not Path(MODEL, "tokenizer.json").exists(), reason="needs the full e5 model in E5_MODEL_DIR")
def test_pruned_model_gives_the_same_vectors(tmp_path):
    pytest.importorskip("onnx")
    from scripts.prune_model import check, prune

    before, after = prune(Path(MODEL), tmp_path / "pruned")
    assert before == 250037 and after < 120000
    assert check(Path(MODEL), tmp_path / "pruned") > 0.9999
