# domain/models/extraction_models.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class ExtractRequest:
    prompt_key: str
    filename: str
    mime_type: str
    file_bytes: bytes
    context: Dict[str, Any]
