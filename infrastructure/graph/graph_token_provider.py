# infrastructure/graph/graph_token_provider.py
from __future__ import annotations

import base64
import json
import logging
import time
from dataclasses import dataclass
from typing import Optional, Tuple

import httpx

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GraphCredentials:
    tenant_id: str
    client_id: str
    client_secret: str


def _try_json(s: str) -> Optional[dict]:
    try:
        return json.loads(s)
    except Exception:
        return None


def _try_b64_json(s: str) -> Optional[dict]:
    try:
        raw = base64.b64decode(s).decode("utf-8")
        return json.loads(raw)
    except Exception:
        return None


def parse_graph_key(graph_key: str) -> Tuple[Optional[GraphCredentials], Optional[str]]:
    data = _try_json(graph_key) or _try_b64_json(graph_key)
    if isinstance(data, dict) and all(k in data for k in ("tenant_id", "client_id", "client_secret")):
        return GraphCredentials(
            tenant_id=str(data["tenant_id"]),
            client_id=str(data["client_id"]),
            client_secret=str(data["client_secret"]),
        ), None

    # fallback: token directo (no recomendado; no refresca)
    return None, graph_key


class GraphTokenProvider:
    def __init__(self, graph_key: str, timeout_s: int) -> None:
        self._creds, self._raw_token = parse_graph_key(graph_key)
        self._timeout_s = timeout_s

        self._cached_token: Optional[str] = None
        self._cached_exp: float = 0.0

    def get_token(self) -> str:
        if self._raw_token:
            return self._raw_token

        if not self._creds:
            raise RuntimeError("GRAPH_KEY no contiene credenciales válidas (JSON/base64 JSON).")

        now = time.time()
        if self._cached_token and now < (self._cached_exp - 60):
            return self._cached_token

        token_url = f"https://login.microsoftonline.com/{self._creds.tenant_id}/oauth2/v2.0/token"
        data = {
            "client_id": self._creds.client_id,
            "client_secret": self._creds.client_secret,
            "grant_type": "client_credentials",
            "scope": "https://graph.microsoft.com/.default",
        }

        with httpx.Client(timeout=self._timeout_s) as client:
            resp = client.post(token_url, data=data)

        if resp.status_code != 200:
            raise RuntimeError(f"Token error {resp.status_code}: {resp.text[:500]}")

        payload = resp.json()
        token = payload["access_token"]
        expires_in = int(payload.get("expires_in", 3599))

        self._cached_token = token
        self._cached_exp = now + expires_in
        return token
