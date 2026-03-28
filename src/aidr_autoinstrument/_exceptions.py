"""Custom exceptions for the AIDR auto-instrumentation agent."""

from __future__ import annotations

from typing import Any


class AIDRError(Exception):
    """Base exception for AIDR auto-instrumentation errors."""


class AIDRBlockedError(AIDRError):
    """Raised when AIDR policy blocks an AI request in enforce mode.

    Attributes:
        summary: Human-readable description from AIDR.
        detectors: Dict of detector results that triggered the block.
    """

    def __init__(
        self, summary: str, detectors: dict[str, Any] | None = None
    ) -> None:
        self.summary = summary
        self.detectors = detectors or {}
        super().__init__(f"AIDR blocked request: {summary}")


class AIDRConfigError(AIDRError):
    """Raised for configuration problems."""
