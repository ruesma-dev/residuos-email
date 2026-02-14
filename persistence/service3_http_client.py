# infrastructure/persistence/service3_http_client.py
from __future__ import annotations

import logging
from typing import Any, Dict

import httpx

from domain.ports.persistence_client import PersistenceClient

logger = logging.getLogger(__name__)


class Service3HttpClient(PersistenceClient):
    def __init__(self, url: str, timeout_s: int) -> None:
        self._url = url
        self._client = httpx.Client(timeout=timeout_s)

    def persist(self, envelope: Dict[str, Any]) -> Dict[str, Any]:
        logger.info("Persistiendo en Servicio3: %s", (envelope.get("meta") or {}).get("source_filename"))
        resp = self._client.post(self._url, json=envelope)
        if resp.status_code < 200 or resp.status_code >= 300:
            raise RuntimeError(f"Servicio3 error {resp.status_code}: {resp.text[:800]}")
        return resp.json()
