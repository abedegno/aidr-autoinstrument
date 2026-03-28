from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

@dataclass
class DetectorResult:
    """Result from a single detector scan."""
    detected: bool = False
    data: dict[str, Any] | None = None
    sanitized_text: str | None = None  # Set only if text was transformed

class BaseDetector(ABC):
    """Base class for all AIDR Lite detectors."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.action = config.get("action", "report")

    @property
    @abstractmethod
    def name(self) -> str:
        """AIDR detector name (e.g., 'malicious_prompt')."""
        ...

    @abstractmethod
    def scan(self, text: str, **kwargs: Any) -> DetectorResult:
        """Scan text and return detection result."""
        ...

    @property
    def can_block(self) -> bool:
        return self.action == "block"

    @property
    def can_redact(self) -> bool:
        return self.action == "redact"
