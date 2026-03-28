from __future__ import annotations

import logging
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)


class LanguageDetector(BaseDetector):
    """Detects language violations using LLM Guard's Language scanner."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._scanner = None
        self._valid_languages = config.get("valid_languages", ["en"])
        try:
            from llm_guard.input_scanners import Language

            self._scanner = Language(
                valid_languages=self._valid_languages,
            )
        except ImportError:
            logger.warning(
                "llm_guard is not installed — LanguageDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "language"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._scanner is None:
            return DetectorResult(detected=False)

        sanitized, is_valid, score = self._scanner.scan(text)
        detected = not is_valid

        action = "blocked" if detected and self.can_block else "reported"

        # Clamp confidence to [0, 1] — LLM Guard returns -1.0 as "no score"
        confidence = max(0.0, min(1.0, score if is_valid else 1.0 - score))
        languages = [
            {"language": lang, "confidence": confidence}
            for lang in self._valid_languages
        ]

        return DetectorResult(
            detected=detected,
            data={
                "action": action,
                "languages": languages,
            },
        )
