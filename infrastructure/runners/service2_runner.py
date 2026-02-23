# infrastructure/runners/service2_runner.py
from __future__ import annotations

import base64
import json
import logging
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class Service2Runner:
    """
    Ejecuta el Servicio 2 (ocr_service) como proceso hijo (CLI) pasándole un JSON por stdin.

    IMPORTANTE:
    El CLI del servicio 2 (extract_stdin.py) espera la clave 'file_base64' (no 'data_b64').
    """

    def __init__(self, cmd: str, workdir: Path, timeout_s: int = 180) -> None:
        self._cmd = cmd
        self._workdir = Path(workdir)
        self._timeout_s = int(timeout_s)

    @staticmethod
    def _split_cmd(cmd: str) -> list[str]:
        # Windows-friendly: no rompe rutas con backslashes
        return shlex.split(cmd, posix=False)

    @staticmethod
    def _infer_kind(filename: str, mime_type: str) -> str:
        name = (filename or "").lower()
        if mime_type == "application/pdf" or name.endswith(".pdf"):
            return "pdf"
        return "image"

    @staticmethod
    def _attach_context(envelope: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Adjunta trazabilidad al envelope sin requerir cambios en el Servicio 2.
        """
        meta = envelope.get("meta")
        if not isinstance(meta, dict):
            meta = {}
            envelope["meta"] = meta

        existing = meta.get("context")
        if existing is None:
            meta["context"] = context
        elif isinstance(existing, dict):
            merged = dict(context)
            merged.update(existing)  # lo existente en envelope tiene prioridad
            meta["context"] = merged
        else:
            meta["context_extra"] = context

        return envelope

    def extract(
        self,
        *,
        prompt_key: str,
        filename: str,
        mime_type: str,
        file_bytes: bytes,
        context: Optional[Dict[str, Any]] = None,
        timeout_s: Optional[int] = None,
    ) -> Dict[str, Any]:
        if not file_bytes:
            raise ValueError("file_bytes vacío (adjunto sin contenido).")

        kind = self._infer_kind(filename, mime_type)
        file_base64 = base64.b64encode(file_bytes).decode("ascii")

        # ⚠️ CLAVE: el Servicio 2 espera 'file_base64'
        payload = {
            "prompt_key": prompt_key,
            "filename": filename,
            "kind": kind,
            "mime_type": mime_type,
            "file_base64": file_base64,
        }

        effective_timeout = int(timeout_s) if timeout_s is not None else self._timeout_s

        logger.info(
            "Servicio2: spawn cmd=%s workdir=%s timeout_s=%s filename=%s kind=%s bytes=%s",
            self._cmd,
            str(self._workdir),
            effective_timeout,
            filename,
            kind,
            len(file_bytes),
        )

        proc = subprocess.run(
            self._split_cmd(self._cmd),
            input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            cwd=str(self._workdir),  # ✅ crítico: .env y rutas relativas del OCR
            env=os.environ.copy(),
            timeout=effective_timeout,
        )

        stdout = proc.stdout.decode("utf-8", errors="replace").strip()
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()

        if proc.returncode != 0:
            raise RuntimeError(
                "Servicio2 rc={rc}\n"
                "CWD={cwd}\n"
                "STDERR:\n{stderr}\n"
                "STDOUT:\n{stdout}\n".format(
                    rc=proc.returncode,
                    cwd=str(self._workdir),
                    stderr=stderr,
                    stdout=stdout,
                )
            )

        if not stdout:
            raise RuntimeError("Servicio2 devolvió stdout vacío (no hay JSON).")

        envelope = json.loads(stdout)
        if not isinstance(envelope, dict):
            raise RuntimeError("Servicio2 devolvió un JSON que no es objeto (dict).")

        if context:
            envelope = self._attach_context(envelope, context)

        return envelope
