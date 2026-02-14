# infrastructure/graph/mail_client.py
from __future__ import annotations

import logging
from typing import Any, Dict, List

import httpx

from infrastructure.graph.token_provider import GraphTokenProvider

logger = logging.getLogger(__name__)


class GraphMailClient:
    def __init__(self, token_provider: GraphTokenProvider, timeout_s: int) -> None:
        self._tp = token_provider
        self._client = httpx.Client(timeout=timeout_s)
        self._base = "https://graph.microsoft.com/v1.0"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._tp.get_token()}"}

    @staticmethod
    def _escape_odata(s: str) -> str:
        return s.replace("'", "''")

    def assert_folder_accessible(self, mailbox: str, folder: str) -> None:
        """
        Verifica que SOURCE_FOLDER es accesible.
        folder puede ser un well-known name como 'inbox' o un folder-id.
        """
        url = f"{self._base}/users/{mailbox}/mailFolders/{folder}"
        resp = self._client.get(url, headers=self._headers(), params={"$select": "id,displayName"})
        if resp.status_code >= 300:
            raise RuntimeError(
                f"Graph folder not accessible ({folder}) {resp.status_code}: {resp.text[:400]}"
            )
        data = resp.json() or {}
        logger.info("SOURCE_FOLDER accesible: %s (%s)", data.get("displayName"), data.get("id"))

    def ensure_folder(self, mailbox: str, display_name: str) -> str:
        """
        Devuelve el id de una carpeta por displayName. Si no existe, la crea.
        """
        url = f"{self._base}/users/{mailbox}/mailFolders"
        params = {
            "$filter": f"displayName eq '{self._escape_odata(display_name)}'",
            "$select": "id,displayName",
        }
        resp = self._client.get(url, headers=self._headers(), params=params)
        if resp.status_code >= 300:
            raise RuntimeError(f"Graph list folders {resp.status_code}: {resp.text[:400]}")

        items = (resp.json() or {}).get("value") or []
        if items:
            folder_id = items[0]["id"]
            logger.info("Carpeta existe: %s id=%s", display_name, folder_id)
            return folder_id

        logger.info("Carpeta no existe, creando: %s", display_name)
        resp2 = self._client.post(url, headers=self._headers(), json={"displayName": display_name})
        if resp2.status_code >= 300:
            raise RuntimeError(f"Graph create folder {resp2.status_code}: {resp2.text[:400]}")
        folder_id = resp2.json()["id"]
        logger.info("Carpeta creada: %s id=%s", display_name, folder_id)
        return folder_id

    def list_unread_with_attachments(self, mailbox: str, folder: str, top: int) -> List[Dict[str, Any]]:
        url = f"{self._base}/users/{mailbox}/mailFolders/{folder}/messages"
        params = {
            "$top": str(top),
            "$select": "id,subject,from,receivedDateTime,isRead,hasAttachments",
            "$orderby": "receivedDateTime desc",
            # Importante para evitar InefficientFilter: receivedDateTime debe estar en el filter
            "$filter": (
                "receivedDateTime ge 1900-01-01T00:00:00Z "
                "and isRead eq false and hasAttachments eq true"
            ),
        }
        resp = self._client.get(url, headers=self._headers(), params=params)
        if resp.status_code >= 300:
            logger.warning(
                "Graph list messages falló (%s). Reintento sin filter. %s",
                resp.status_code,
                resp.text[:300],
            )
            params.pop("$filter", None)
            resp = self._client.get(url, headers=self._headers(), params=params)

        if resp.status_code >= 300:
            raise RuntimeError(f"Graph list messages {resp.status_code}: {resp.text[:400]}")

        items = (resp.json() or {}).get("value") or []
        out = []
        for m in items:
            if m.get("isRead") is True:
                continue
            if m.get("hasAttachments") is not True:
                continue
            out.append(m)
        return out

    def list_attachments(self, mailbox: str, message_id: str) -> List[Dict[str, Any]]:
        """
        OJO: No se puede pedir '@odata.type' en $select. Graph devuelve 400.
        """
        url = f"{self._base}/users/{mailbox}/messages/{message_id}/attachments"

        # ✅ FIX: quitamos '@odata.type' del select
        params = {"$select": "id,name,contentType,size,isInline"}

        resp = self._client.get(url, headers=self._headers(), params=params)
        if resp.status_code >= 300:
            raise RuntimeError(f"Graph list attachments {resp.status_code}: {resp.text[:400]}")

        return (resp.json() or {}).get("value") or []

    def download_attachment_value(self, mailbox: str, message_id: str, attachment_id: str) -> bytes:
        url = f"{self._base}/users/{mailbox}/messages/{message_id}/attachments/{attachment_id}/$value"
        resp = self._client.get(url, headers=self._headers())
        if resp.status_code >= 300:
            raise RuntimeError(f"Graph attachment $value {resp.status_code}: {resp.text[:400]}")
        return resp.content

    def move_message(self, mailbox: str, message_id: str, destination_folder_id: str) -> None:
        url = f"{self._base}/users/{mailbox}/messages/{message_id}/move"
        resp = self._client.post(url, headers=self._headers(), json={"destinationId": destination_folder_id})
        if resp.status_code >= 300:
            raise RuntimeError(f"Graph move {resp.status_code}: {resp.text[:400]}")
