from __future__ import annotations

import logging
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)


class TopicDetector(BaseDetector):
    """Detects banned topics and toxicity using LLM Guard's BanTopics and Toxicity scanners."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._ban_topics_scanner = None
        self._toxicity_scanner = None
        try:
            from llm_guard.input_scanners import BanTopics, Toxicity

            topics = config.get("topics", [])
            if topics:
                self._ban_topics_scanner = BanTopics(
                    topics=topics,
                    threshold=config.get("threshold", 0.75),
                )

            self._toxicity_scanner = Toxicity(
                threshold=config.get("toxicity_threshold", 0.5),
            )
        except ImportError:
            logger.warning(
                "llm_guard is not installed — TopicDetector will be disabled"
            )

    @property
    def name(self) -> str:
        return "topic"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._ban_topics_scanner is None and self._toxicity_scanner is None:
            return DetectorResult(detected=False)

        topics_found: list[dict[str, Any]] = []
        detected = False

        # Run toxicity scanner
        if self._toxicity_scanner is not None:
            sanitized, is_valid, score = self._toxicity_scanner.scan(text)
            if not is_valid:
                detected = True
                topics_found.append({"topic": "toxicity", "confidence": max(0.0, min(1.0, score))})

        # Run ban topics scanner
        if self._ban_topics_scanner is not None:
            sanitized, is_valid, score = self._ban_topics_scanner.scan(text)
            if not is_valid:
                detected = True
                topics_found.append({"topic": "banned_topic", "confidence": max(0.0, min(1.0, score))})

        action = "blocked" if detected and self.can_block else "reported"

        return DetectorResult(
            detected=detected,
            data={
                "action": action,
                "topics": topics_found,
            },
        )
