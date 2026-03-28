from __future__ import annotations

import logging
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)


class CompetitorsDetector(BaseDetector):
    """Detects competitor mentions using LLM Guard's BanCompetitors scanner."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._scanner = None
        self._competitors = config.get("competitors", [])
        if not self._competitors:
            logger.info(
                "No competitors configured — CompetitorsDetector will be inactive"
            )
            return
        try:
            from llm_guard.input_scanners import BanCompetitors

            self._scanner = BanCompetitors(
                competitors=self._competitors,
                threshold=0.5,
                redact=False,
            )
        except ImportError:
            logger.warning(
                "llm_guard is not installed — CompetitorsDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "competitors"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._scanner is None:
            return DetectorResult(detected=False)

        sanitized, is_valid, score = self._scanner.scan(text)
        detected = not is_valid

        if not detected:
            return DetectorResult(detected=False)

        # Extract competitor names that were found in the text
        found_competitors = [
            c for c in self._competitors if c.lower() in text.lower()
        ]

        action = "blocked" if detected and self.can_block else "reported"

        return DetectorResult(
            detected=True,
            data={
                "action": action,
                "entities": found_competitors,
            },
        )
