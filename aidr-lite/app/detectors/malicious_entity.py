from __future__ import annotations

import logging
import re
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)

_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+")


class MaliciousEntityDetector(BaseDetector):
    """Detects malicious URLs using LLM Guard's MaliciousURLs output scanner."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._scanner = None
        try:
            from llm_guard.output_scanners import MaliciousURLs

            self._scanner = MaliciousURLs(
                threshold=config.get("threshold", 0.5),
            )
        except ImportError:
            logger.warning(
                "llm_guard is not installed — MaliciousEntityDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "malicious_entity"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._scanner is None:
            return DetectorResult(detected=False)

        # MaliciousURLs is an output scanner; it takes (prompt, output) args.
        # The caller is responsible for only invoking this on output event_type.
        prompt = kwargs.get("prompt", text)  # Use text itself as fallback
        sanitized, is_valid, score = self._scanner.scan(prompt, text)
        detected = not is_valid

        if not detected:
            return DetectorResult(detected=False)

        # Extract URLs from the original text to report them
        entities: list[dict[str, Any]] = []
        for match in _URL_PATTERN.finditer(text):
            url = match.group(0)
            entities.append(
                {
                    "type": "URL",
                    "value": url,
                    "start_pos": match.start(),
                    "raw": url,
                }
            )

        return DetectorResult(
            detected=True,
            data={"entities": entities} if entities else None,
        )
