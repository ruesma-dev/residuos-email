# infrastructure/runners/service3_runner.py
from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


class Service3Runner:
    def __init__(self, cmd: str, timeout_s: int, workdir: Optional[str] = None) -> None:
        self._cmd = shlex.split(cmd, posix=False)
        self._timeout_s = timeout_s
        self._workdir = Path(workdir).resolve() if workdir else self._infer_workdir_from_python(self._cmd)

    @staticmethod
    def _infer_workdir_from_python(cmd_parts: list[str]) -> Optional[Path]:
        if not cmd_parts:
            return None
        exe = Path(cmd_parts[0])
        if not exe.exists():
            return None
        for parent in exe.resolve().parents:
            if parent.name.lower() == ".venv":
                return parent.parent
        return None

    def persist(self, envelope: Dict[str, Any]) -> Dict[str, Any]:
        proc = subprocess.run(
            self._cmd,
            input=json.dumps(envelope, ensure_ascii=False),
            text=True,
            capture_output=True,
            timeout=self._timeout_s,
            cwd=str(self._workdir) if self._workdir else None,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Servicio3 rc={proc.returncode}\nSTDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}"
            )

        return json.loads(proc.stdout)
