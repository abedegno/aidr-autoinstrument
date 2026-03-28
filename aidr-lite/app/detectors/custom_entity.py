from __future__ import annotations

import logging
import re
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)


class CustomEntityDetector(BaseDetector):
    """Detects custom entities via regex patterns using LLM Guard's Regex scanner."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._scanner = None
        self._patterns = config.get("patterns", [])
        if not self._patterns:
            logger.info(
                "No patterns configured — CustomEntityDetector will be inactive"
            )
            return
        try:
            from llm_guard.input_scanners import Regex

            self._scanner = Regex(
                patterns=self._patterns,
                is_blocked=True,
            )
        except ImportError:
            logger.warning(
                "llm_guard is not installed — CustomEntityDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "custom_entity"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._scanner is None:
            return DetectorResult(detected=False)

        sanitized, is_valid, score = self._scanner.scan(text)
        detected = not is_valid

        if not detected:
            return DetectorResult(detected=False)

        # Find matches using the configured patterns directly
        entities: list[dict[str, Any]] = []
        for pattern in self._patterns:
            try:
                for match in re.finditer(pattern, text):
                    entities.append(
                        {
                            "type": "CUSTOM",
                            "value": match.group(0),
                            "action": "redacted:replaced",
                            "start_pos": match.start(),
                        }
                    )
            except re.error:
                logger.warning("Invalid regex pattern: %s", pattern)

        return DetectorResult(
            detected=len(entities) > 0,
            data={"entities": entities} if entities else None,
            sanitized_text=sanitized if entities else None,
        )
