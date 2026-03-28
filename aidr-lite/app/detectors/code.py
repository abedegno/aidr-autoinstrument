from __future__ import annotations

import logging
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)


class CodeDetector(BaseDetector):
    """Detects code snippets using LLM Guard's Code scanner."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._scanner = None
        self._languages = config.get("languages", ["Python"])
        try:
            from llm_guard.input_scanners import Code

            self._scanner = Code(
                languages=self._languages,
                is_blocked=config.get("is_blocked", True),
                threshold=config.get("threshold", 0.5),
            )
        except ImportError:
            logger.warning(
                "llm_guard is not installed — CodeDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "code"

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
                "language": self._languages[0] if self._languages else "Unknown",
            },
        )
