from __future__ import annotations

import logging
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)


class MaliciousPromptDetector(BaseDetector):
    """Detects prompt injection attacks using LLM Guard's PromptInjection scanner."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._scanner = None
        try:
            from llm_guard.input_scanners import PromptInjection

            self._scanner = PromptInjection(
                threshold=config.get("threshold", 0.9),
            )
        except ImportError:
            logger.warning(
                "llm_guard is not installed — MaliciousPromptDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "malicious_prompt"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._scanner is None:
            return DetectorResult(detected=False)

        sanitized, is_valid, score = self._scanner.scan(text)
        detected = not is_valid

        action = "blocked" if detected and self.can_block else "reported"

        return DetectorResult(
            detected=detected,
            data={
                "action": action,
                "analyzer_responses": [
                    {
                        "analyzer": "LLMGuard/deberta-v3-prompt-injection-v2",
                        "confidence": max(0.0, min(1.0, score)),
                    }
                ],
            },
        )
