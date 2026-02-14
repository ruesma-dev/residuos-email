# infrastructure/runners/service2_runner.py
from __future__ import annotations

import base64
import json
import shlex
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


class Service2Runner:
    def __init__(self, cmd: str, timeout_s: int, workdir: Optional[str] = None) -> None:
        self._cmd = shlex.split(cmd, posix=False)
        self._timeout_s = timeout_s
        self._workdir = Path(workdir).resolve() if workdir else self._infer_workdir_from_python(self._cmd)

    @staticmethod
    def _infer_workdir_from_python(cmd_parts: list[str]) -> Optional[Path]:
        """
        Si el cmd apunta a ...\\<project>\\.venv\\Scripts\\python.exe,
        inferimos <project> como workdir.
        """
        if not cmd_parts:
            return None

        exe = Path(cmd_parts[0])
        if not exe.exists():
            return None

        for parent in exe.resolve().parents:
            if parent.name.lower() == ".venv":
                return parent.parent  # <project>
        return None

    def extract(
        self,
        *,
        prompt_key: str,
        filename: str,
        mime_type: str,
        file_bytes: bytes,
        context: Dict[str, Any],
    ) -> Dict[str, Any]:
        payload = {
            "prompt_key": prompt_key,
            "filename": filename,
            "mime_type": mime_type,
            "file_base64": base64.b64encode(file_bytes).decode("utf-8"),
            "context": context,
        }

        proc = subprocess.run(
            self._cmd,
            input=json.dumps(payload, ensure_ascii=False),
            text=True,
            capture_output=True,
            timeout=self._timeout_s,
            cwd=str(self._workdir) if self._workdir else None,
        )

        if proc.returncode != 0:
            raise RuntimeError(f"Servicio2 rc={proc.returncode}: {proc.stderr[:800]}")

        return json.loads(proc.stdout)
