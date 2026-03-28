from __future__ import annotations

import logging
import re
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)

_REDACTED_PATTERN = re.compile(r"\[REDACTED_([A-Z_]+?)_(\d+)\]")


class PIIDetector(BaseDetector):
    """Detects and redacts PII using LLM Guard's Anonymize scanner."""

    def __init__(self, config: dict[str, Any], **kwargs: Any) -> None:
        super().__init__(config)
        self._scanner = None
        self._vault = None
        try:
            from llm_guard.input_scanners import Anonymize
            from llm_guard.vault import Vault

            # Create a throwaway vault at construction time so Presidio
            # engines are initialized once (expensive ~1s setup).
            self._vault = Vault()
            self._scanner = Anonymize(vault=self._vault)
        except ImportError:
            logger.warning(
                "llm_guard is not installed — PIIDetector will be disabled"
            )

    def set_vault(self, vault: Any) -> None:
        """Swap the vault before scanning (per-request vaults)."""
        if self._scanner is not None:
            self._scanner._vault = vault

    @property
    def name(self) -> str:
        return "pii"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        if self._scanner is None:
            return DetectorResult(detected=False)

        sanitized, is_valid, score = self._scanner.scan(text)

        if sanitized == text:
            return DetectorResult(detected=False)

        entities: list[dict[str, Any]] = []
        for match in _REDACTED_PATTERN.finditer(sanitized):
            entity_type = match.group(1)
            token = match.group(0)
            entities.append(
                {
                    "type": entity_type,
                    "value": token,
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
