# application/pipelines/polling_pipeline.py
from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import httpx

from config.settings import Settings
from infrastructure.graph.mail_client import GraphMailClient
from infrastructure.graph.token_provider import GraphTokenTransientError
from infrastructure.runners.service2_runner import Service2Runner
from infrastructure.runners.service3_runner import Service3Runner

logger = logging.getLogger(__name__)

SUPPORTED_EXTS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}


@dataclass(frozen=True)
class PollingPipeline:
    graph: GraphMailClient
    runner2: Service2Runner
    runner3: Service3Runner

    def run_forever(self, settings: Settings) -> None:
        """
        Bucle infinito:
        - Primero bootstrap (carpetas) con reintento ante fallos transitorios.
        - Luego polling normal.
        """
        processed_id, errors_id = self._bootstrap_with_retry(settings)

        while True:
            try:
                self._run_once(settings, processed_id, errors_id)

            except (httpx.HTTPError, GraphTokenTransientError) as exc:
                # Red/DNS/TLS/429/5xx en Graph o token
                logger.warning("Fallo transitorio de red/Graph (se continuará): %s", exc)

            except Exception:
                logger.exception("Fallo en ciclo (se continuará).")

            time.sleep(settings.poll_interval_s)

    def _bootstrap_with_retry(self, settings: Settings) -> Tuple[str, str]:
        """
        Inicializa acceso a carpetas. Si hay problemas transitorios de red/tokens,
        reintenta sin matar el servicio.
        """
        mailbox = settings.mailbox_address
        sleep_s = min(15, max(3, settings.poll_interval_s // 4))

        while True:
            try:
                self.graph.assert_folder_accessible(mailbox, settings.source_folder)
                processed_id = self.graph.ensure_folder(mailbox, settings.folder_procesados)
                errors_id = self.graph.ensure_folder(mailbox, settings.folder_errores)
                logger.info("Folders OK. processed_id=%s errors_id=%s", processed_id, errors_id)
                return processed_id, errors_id

            except (httpx.HTTPError, GraphTokenTransientError) as exc:
                logger.warning("Bootstrap Graph falló (transitorio). Reintentando: %s", exc)
                time.sleep(sleep_s)

            except Exception:
                # Fallo “duro” (credenciales mal, permisos, folder no existe, etc.)
                logger.exception("Bootstrap Graph falló (no recuperable). Abortando.")
                raise

    @staticmethod
    def _is_supported_filename(filename: str) -> bool:
        lower = filename.lower().strip()
        return any(lower.endswith(ext) for ext in SUPPORTED_EXTS)

    def _run_once(self, settings: Settings, processed_id: str, errors_id: str) -> None:
        mailbox = settings.mailbox_address

        msgs = self.graph.list_unread_with_attachments(
            mailbox=mailbox,
            folder=settings.source_folder,
            top=settings.max_emails,
        )
        logger.info("Ciclo: emails candidatos=%s", len(msgs))

        for m in msgs:
            msg_id = m["id"]
            subject = m.get("subject") or ""
            received = m.get("receivedDateTime")

            ok_email = True
            list_attachments_failed = False

            logger.info("Email id=%s subject=%s", msg_id, subject)

            try:
                atts = self.graph.list_attachments(mailbox, msg_id)
            except Exception as exc:
                list_attachments_failed = True
                ok_email = False
                logger.exception("No se pudieron listar adjuntos. id=%s err=%s", msg_id, exc)
                atts = []

            relevant: List[Dict[str, Any]] = []
            for a in atts:
                name = (a.get("name") or "").strip()
                if not name:
                    continue

                if a.get("isInline") is True:
                    continue

                if not self._is_supported_filename(name):
                    continue

                size = int(a.get("size") or 0)
                if size > settings.max_attachment_mb * 1024 * 1024:
                    logger.warning("Adjunto demasiado grande, email irá a errores. %s", name)
                    ok_email = False
                    continue

                relevant.append(a)

            if not relevant and ok_email:
                logger.warning("Email sin adjuntos relevantes. id=%s", msg_id)
                ok_email = False

            for a in relevant:
                if not ok_email:
                    break

                att_id = a["id"]
                name = a.get("name") or "attachment.bin"
                mime_type = a.get("contentType") or "application/octet-stream"

                try:
                    file_bytes = self.graph.download_attachment_value(mailbox, msg_id, att_id)
                    sha256 = hashlib.sha256(file_bytes).hexdigest()

                    context: Dict[str, Any] = {
                        "email": {"id": msg_id, "subject": subject, "receivedDateTime": received},
                        "attachment": {"id": att_id, "name": name, "mime_type": mime_type, "sha256": sha256},
                    }

                    envelope = self.runner2.extract(
                        prompt_key=settings.prompt_key,
                        filename=name,
                        mime_type=mime_type,
                        file_bytes=file_bytes,
                        context=context,
                    )

                    meta = envelope.get("meta") or {}
                    meta["source_sha256"] = meta.get("source_sha256") or sha256
                    envelope["meta"] = meta

                    res3 = self.runner3.persist(envelope)
                    if not res3.get("ok"):
                        raise RuntimeError(f"Servicio3 devolvió ok=false: {res3}")

                    logger.info("Adjunto OK -> persistido. %s", name)

                except Exception as exc:
                    ok_email = False
                    logger.exception("Fallo adjunto. email=%s att=%s err=%s", msg_id, name, exc)

            try:
                if ok_email:
                    self.graph.move_message(mailbox, msg_id, processed_id)
                    logger.info("Email movido a PROCESADOS. id=%s", msg_id)
                else:
                    self.graph.move_message(mailbox, msg_id, errors_id)
                    if list_attachments_failed:
                        logger.info("Email movido a ERRORES (fallo listando adjuntos). id=%s", msg_id)
                    else:
                        logger.info("Email movido a ERRORES. id=%s", msg_id)
            except Exception:
                logger.exception("No se pudo mover email. id=%s", msg_id)