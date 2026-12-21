"""A minimal Entra ID client-credentials token for Cosmos, without azure-identity.

The API signs in as a service principal (managed functions have no managed identity). The
azure-identity package would do this, but it pulls in msal and cryptography (~20 MB installed),
and the Static Web App must fit in 250 MB. Getting a token with a client secret is one HTTPS POST,
so this class does just that and implements the ``get_token`` method azure-core asks for.
Ingestion, which runs in GitHub Actions, keeps azure-identity's AzureCliCredential.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, NamedTuple

AUTHORITY = "https://login.microsoftonline.com"
REFRESH_MARGIN_S = 300


class AccessToken(NamedTuple):  # the shape of azure.core.credentials.AccessToken
    token: str
    expires_on: int


class ClientSecretToken:
    def __init__(self, tenant_id: str, client_id: str, client_secret: str, post=None) -> None:
        self.url = f"{AUTHORITY}/{tenant_id}/oauth2/v2.0/token"
        self.client_id = client_id
        self._secret = client_secret
        self._post = post or self._urllib_post
        self._cache: dict[str, AccessToken] = {}
        self._lock = threading.Lock()

    def __repr__(self) -> str:  # never print the secret
        return f"ClientSecretToken(client_id={self.client_id!r})"

    @staticmethod
    def _urllib_post(url: str, form: dict) -> dict:
        data = urllib.parse.urlencode(form).encode()
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())

    def get_token(self, *scopes: str, **_: Any) -> AccessToken:
        scope = " ".join(scopes)
        with self._lock:
            cached = self._cache.get(scope)
            if cached and cached.expires_on - REFRESH_MARGIN_S > time.time():
                return cached
            body = self._post(self.url, {"grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self._secret, "scope": scope})
            token = AccessToken(body["access_token"], int(time.time()) + int(body.get("expires_in", 3600)))
            self._cache[scope] = token
            return token

    def close(self) -> None:
        pass
