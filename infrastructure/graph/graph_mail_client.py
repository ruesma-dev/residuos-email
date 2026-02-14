# infrastructure/graph/graph_mail_client.py
from __future__ import annotations

import logging
from typing import List, Optional

import httpx

from domain.models.email_models import EmailAttachment, EmailMessage
from domain.ports.mailbox_client import MailboxClient
from infrastructure.graph.graph_token_provider import GraphTokenProvider

logger = logging.getLogger(__name__)


class GraphMailClient(MailboxClient):
    def __init__(self, token_provider: GraphTokenProvider, timeout_s: int) -> None:
        self._token_provider = token_provider
        self._client = httpx.Client(timeout=timeout_s)
        self._base = "https://graph.microsoft.com/v1.0"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._token_provider.get_token()}"}

    @staticmethod
    def _escape_odata_string(value: str) -> str:
        # OData string escape: ' -> ''
        return value.replace("'", "''")

    def ensure_folder(self, mailbox: str, display_name: str) -> str:
        # List mailFolders + filter por displayName :contentReference[oaicite:2]{index=2}
        url = f"{self._base}/users/{mailbox}/mailFolders"
        name = self._escape_odata_string(display_name)
        params = {"$filter": f"displayName eq '{name}'", "$select": "id,displayName"}

        resp = self._client.get(url, headers=self._headers(), params=params)
        if resp.status_code >= 300:
            raise RuntimeError(f"Graph list mailFolders error {resp.status_code}: {resp.text[:500]}")
        items = (resp.json() or {}).get("value") or []
        if items:
            return items[0]["id"]

        # Create mailFolder :contentReference[oaicite:3]{index=3}
        resp2 = self._client.post(url, headers=self._headers(), json={"displayName": display_name})
        if resp2.status_code >= 300:
            raise RuntimeError(f"Graph create mailFolder error {resp2.status_code}: {resp2.text[:500]}")
        return resp2.json()["id"]

    def list_unread_messages(self, mailbox: str, folder: str, top: int) -> List[EmailMessage]:
        # folder puede ser "inbox" (well-known) :contentReference[oaicite:4]{index=4}
        url = f"{self._base}/users/{mailbox}/mailFolders/{folder}/messages"
        params = {
            "$top": str(top),
            "$select": "id,subject,from,receivedDateTime,isRead,hasAttachments",
            "$orderby": "receivedDateTime desc",
            "$filter": "isRead eq false and hasAttachments eq true",
        }

        resp = self._client.get(url, headers=self._headers(), params=params)
        if resp.status_code >= 300:
            # fallback sin filter si el tenant no acepta el filtro
            logger.warning("Graph list messages falló con filtro, reintentando sin filtro. %s", resp.text[:300])
            params.pop("$filter", None)
            resp = self._client.get(url, headers=self._headers(), params=params)

        if resp.status_code >= 300:
            raise RuntimeError(f"Graph list messages error {resp.status_code}: {resp.text[:500]}")

        data = resp.json() or {}
        msgs = data.get("value") or []

        result: List[EmailMessage] = []
        for m in msgs:
            # si hemos caído en el fallback, filtramos aquí
            if m.get("isRead") is True:
                continue
            if m.get("hasAttachments") is not True:
                continue

            sender = None
            fr = m.get("from") or {}
            email_addr = (fr.get("emailAddress") or {})
            sender = email_addr.get("address")

            result.append(
                EmailMessage(
                    id=m["id"],
                    subject=str(m.get("subject") or ""),
                    sender=sender,
                    received_datetime=m.get("receivedDateTime"),
                )
            )
        return result

    def list_attachments(self, mailbox: str, message_id: str) -> List[EmailAttachment]:
        # List attachments :contentReference[oaicite:5]{index=5}
        url = f"{self._base}/users/{mailbox}/messages/{message_id}/attachments"
        params = {"$select": "id,name,contentType,size,isInline,@odata.type"}

        resp = self._client.get(url, headers=self._headers(), params=params)
        if resp.status_code >= 300:
            raise RuntimeError(f"Graph list attachments error {resp.status_code}: {resp.text[:500]}")

        items = (resp.json() or {}).get("value") or []
        out: List[EmailAttachment] = []
        for a in items:
            out.append(
                EmailAttachment(
                    id=a["id"],
                    name=str(a.get("name") or "attachment.bin"),
                    content_type=str(a.get("contentType") or "application/octet-stream"),
                    size=int(a.get("size") or 0),
                    is_inline=bool(a.get("isInline") or False),
                    odata_type=str(a.get("@odata.type") or ""),
                )
            )
        return out

    def download_attachment_value(self, mailbox: str, message_id: str, attachment_id: str) -> bytes:
        # Get raw contents: /$value :contentReference[oaicite:6]{index=6}
        url = f"{self._base}/users/{mailbox}/messages/{message_id}/attachments/{attachment_id}/$value"
        resp = self._client.get(url, headers=self._headers())

        if resp.status_code >= 300:
            raise RuntimeError(f"Graph attachment $value error {resp.status_code}: {resp.text[:500]}")
        return resp.content

    def move_message(self, mailbox: str, message_id: str, destination_folder_id: str) -> None:
        # message: move :contentReference[oaicite:7]{index=7}
        url = f"{self._base}/users/{mailbox}/messages/{message_id}/move"
        resp = self._client.post(url, headers=self._headers(), json={"destinationId": destination_folder_id})
        if resp.status_code >= 300:
            raise RuntimeError(f"Graph move message error {resp.status_code}: {resp.text[:500]}")
