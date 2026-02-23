# infrastructure/runners/service3_runner.py
from __future__ import annotations

import json
import logging
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class Service3Runner:
    """
    Ejecuta el Servicio 3 (residuos-persistence) como proceso hijo (CLI),
    pasándole el envelope JSON por stdin.
    """

    def __init__(self, cmd: str, workdir: Path, timeout_s: int = 120) -> None:
        self._cmd = cmd
        self._workdir = Path(workdir)
        self._timeout_s = int(timeout_s)

    @staticmethod
    def _split_cmd(cmd: str) -> list[str]:
        return shlex.split(cmd, posix=False)

    def persist(self, envelope: Dict[str, Any], timeout_s: Optional[int] = None) -> Dict[str, Any]:
        effective_timeout = int(timeout_s) if timeout_s is not None else self._timeout_s

        logger.info(
            "Servicio3: spawn cmd=%s workdir=%s timeout_s=%s",
            self._cmd,
            str(self._workdir),
            effective_timeout,
        )

        proc = subprocess.run(
            self._split_cmd(self._cmd),
            input=json.dumps(envelope, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            cwd=str(self._workdir),
            env=os.environ.copy(),
            timeout=effective_timeout,
        )

        stdout = proc.stdout.decode("utf-8", errors="replace").strip()
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()

        if proc.returncode != 0:
            raise RuntimeError(
                "Servicio3 rc={rc}\nCWD={cwd}\nSTDERR:\n{stderr}\nSTDOUT:\n{stdout}\n".format(
                    rc=proc.returncode,
                    cwd=str(self._workdir),
                    stderr=stderr,
                    stdout=stdout,
                )
            )

        return json.loads(stdout) if stdout else {"ok": True}
