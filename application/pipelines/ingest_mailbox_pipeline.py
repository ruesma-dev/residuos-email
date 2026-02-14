# application/pipelines/ingest_mailbox_pipeline.py
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import Any, Dict, List

from config.settings import Settings
from domain.models.extraction_models import ExtractRequest
from domain.ports.extractor_runner import ExtractorRunner
from domain.ports.mailbox_client import MailboxClient
from domain.ports.persistence_client import PersistenceClient

logger = logging.getLogger(__name__)

SUPPORTED_EXTS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}


@dataclass(frozen=True)
class PipelineResult:
    ok: bool
    processed_emails: int
    failed_emails: int


class IngestMailboxPipeline:
    def __init__(self, mailbox: MailboxClient, extractor: ExtractorRunner, persistence: PersistenceClient) -> None:
        self._mailbox = mailbox
        self._extractor = extractor
        self._persistence = persistence

    @staticmethod
    def _is_supported_filename(name: str) -> bool:
        lower = name.lower().strip()
        return any(lower.endswith(ext) for ext in SUPPORTED_EXTS)

    def run(self, settings: Settings) -> PipelineResult:
        mailbox = settings.mailbox_address

        processed_folder_id = self._mailbox.ensure_folder(mailbox, settings.folder_procesados)
        errors_folder_id = self._mailbox.ensure_folder(mailbox, settings.folder_errores)

        messages = self._mailbox.list_unread_messages(
            mailbox=mailbox,
            folder=settings.source_folder,
            top=settings.max_emails,
        )

        logger.info("Mensajes encontrados=%s", len(messages))

        processed = 0
        failed = 0

        for msg in messages:
            logger.info("Email id=%s subject=%s", msg.id, msg.subject)

            ok_email = True

            try:
                attachments = self._mailbox.list_attachments(mailbox, msg.id)
            except Exception as exc:
                logger.exception("No se pudieron listar adjuntos. msg_id=%s err=%s", msg.id, exc)
                attachments = []
                ok_email = False

            relevant = []
            for att in attachments:
                if att.is_inline:
                    continue
                if "fileAttachment" not in (att.odata_type or ""):
                    continue
                if not self._is_supported_filename(att.name):
                    continue

                size_mb = att.size / (1024 * 1024)
                if size_mb > settings.max_attachment_mb:
                    logger.warning("Adjunto demasiado grande: %s (%.2f MB)", att.name, size_mb)
                    ok_email = False
                    continue

                relevant.append(att)

            if not relevant:
                logger.warning("Sin adjuntos relevantes en el email. msg_id=%s", msg.id)
                ok_email = False

            for att in relevant:
                if not ok_email:
                    break

                try:
                    file_bytes = self._mailbox.download_attachment_value(mailbox, msg.id, att.id)
                    sha256 = hashlib.sha256(file_bytes).hexdigest()

                    context: Dict[str, Any] = {
                        "email": {
                            "id": msg.id,
                            "subject": msg.subject,
                            "from": msg.sender,
                            "receivedDateTime": msg.received_datetime,
                        },
                        "attachment": {
                            "id": att.id,
                            "name": att.name,
                            "contentType": att.content_type,
                            "size": att.size,
                            "sha256": sha256,
                        },
                    }

                    req = ExtractRequest(
                        prompt_key=settings.prompt_key,
                        filename=att.name,
                        mime_type=att.content_type,
                        file_bytes=file_bytes,
                        context=context,
                    )

                    envelope = self._extractor.extract(req)

                    # Enriquecemos/aseguramos meta mínima para persistencia
                    meta = envelope.get("meta") or {}
                    meta.setdefault("prompt_key", settings.prompt_key)
                    meta.setdefault("source_filename", att.name)
                    meta.setdefault("source_mime_type", att.content_type)
                    meta.setdefault("source_sha256", sha256)
                    meta.setdefault("context", context)
                    envelope["meta"] = meta

                    self._persistence.persist(envelope)

                    logger.info("Adjunto OK: %s", att.name)

                except Exception as exc:
                    ok_email = False
                    logger.exception("Fallo procesando adjunto. email=%s att=%s err=%s", msg.id, att.name, exc)

            try:
                if ok_email:
                    self._mailbox.move_message(mailbox, msg.id, processed_folder_id)
                    processed += 1
                    logger.info("Email movido a PROCESADOS: %s", msg.id)
                else:
                    self._mailbox.move_message(mailbox, msg.id, errors_folder_id)
                    failed += 1
                    logger.info("Email movido a ERRORES: %s", msg.id)
            except Exception as exc:
                failed += 1
                logger.exception("No se pudo mover email. msg_id=%s err=%s", msg.id, exc)

        return PipelineResult(ok=(failed == 0), processed_emails=processed, failed_emails=failed)
