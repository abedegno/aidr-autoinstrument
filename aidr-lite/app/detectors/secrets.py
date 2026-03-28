from __future__ import annotations

import logging
import re
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)

_REDACTED_TOKEN = re.compile(r"\[REDACTED\]")


class SecretsDetector(BaseDetector):
    """Detects secrets (API keys, tokens, etc.) using LLM Guard's Secrets scanner."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._scanner = None
        try:
            from llm_guard.input_scanners import Secrets

            self._scanner = Secrets()
        except ImportError:
            logger.warning(
                "llm_guard is not installed — SecretsDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "secrets"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._scanner is None:
            return DetectorResult(detected=False)

        sanitized, is_valid, score = self._scanner.scan(text)

        if sanitized == text:
            return DetectorResult(detected=False)

        entities: list[dict[str, Any]] = []
        for match in _REDACTED_TOKEN.finditer(sanitized):
            entities.append(
                {
                    "type": "API_KEY",
                    "value": "[REDACTED]",
                    "action": "redacted:replaced",
                    "start_pos": match.start(),
                }
            )

        detected = len(entities) > 0

        return DetectorResult(
            detected=detected,
            data={"entities": entities} if detected else None,
            sanitized_text=sanitized if detected else None,
        )
