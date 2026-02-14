# domain/ports/extractor_runner.py
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict

from domain.models.extraction_models import ExtractRequest


class ExtractorRunner(ABC):
    @abstractmethod
    def extract(self, req: ExtractRequest) -> Dict[str, Any]:
        raise NotImplementedError
