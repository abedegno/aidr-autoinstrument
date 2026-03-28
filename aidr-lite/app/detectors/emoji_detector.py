from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any

from .base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)

_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F600-\U0001F64F"  # emoticons
    "\U0001F300-\U0001F5FF"  # symbols & pictographs
    "\U0001F680-\U0001F6FF"  # transport & map symbols
    "\U0001F1E0-\U0001F1FF"  # flags
    "\U00002702-\U000027B0"  # dingbats
    "\U000024C2-\U0001F251"  # enclosed characters
    "\U0000200D"             # zero width joiner
    "\U0000FE0F"             # variation selector
    "]+",
    re.UNICODE,
)


def _emoji_slug(char: str) -> str:
    """Derive a slug from the unicode name of the emoji character."""
    try:
        name = unicodedata.name(char, "")
        if name:
            return name.lower().replace(" ", "_").replace("-", "_")
    except (TypeError, ValueError):
        pass
    return "unknown"


class EmojiDetector(BaseDetector):
    """Detects emoji characters in text using regex (no LLM Guard dependency)."""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)

    @property
    def name(self) -> str:
        return "emoji"

    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        matches = _EMOJI_PATTERN.findall(text)

        if not matches:
            return DetectorResult(detected=False)

        emojis: list[dict[str, str]] = []
        seen: set[str] = set()
        for match in matches:
            for char in match:
                # Skip zero-width joiner and variation selector
                if char in ("\u200d", "\ufe0f"):
                    continue
                if char not in seen:
                    seen.add(char)
                    emojis.append(
                        {
                            "slug": _emoji_slug(char),
                            "char": char,
                        }
                    )

        if not emojis:
            return DetectorResult(detected=False)

        action = "blocked" if self.can_block else "reported"

        return DetectorResult(
            detected=True,
            data={
                "action": action,
                "emojis": emojis,
            },
        )
