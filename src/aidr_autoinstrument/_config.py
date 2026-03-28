"""Configuration for the AIDR auto-instrumentation agent."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class AIDRConfig:
    """Configuration sourced from environment variables or explicit values.

    Environment variables:
        CS_AIDR_BASE_URL   - AIDR API base URL (e.g. https://api.crowdstrike.com/aidr/aiguard)
        CS_AIDR_TOKEN      - AIDR collector API token (pts_...)
        CS_AIDR_APP_ID     - Application identifier for AIDR logs
        CS_AIDR_APP_NAME   - Application display name for AIDR logs
        CS_AIDR_USER_ID    - User identifier (defaults to $USER)
        CS_AIDR_MODE       - Enforcement mode: "enforce" (default), "monitor", "dry-run"
        CS_AIDR_LOG_LEVEL  - Logging verbosity: "debug", "info" (default), "warning", "error"
        CS_AIDR_TIMEOUT    - Request timeout in seconds (default: 10)
    """

    base_url: str = field(
        default_factory=lambda: os.environ.get(
            "CS_AIDR_BASE_URL",
            os.environ.get(
                "CS_AIDR_BASE_URL_TEMPLATE", ""
            ).replace("{SERVICE_NAME}", "aiguard"),
        )
    )
    token: str = field(default_factory=lambda: os.environ.get("CS_AIDR_TOKEN", ""))
    app_id: str = field(
        default_factory=lambda: os.environ.get("CS_AIDR_APP_ID", "aidr-autoinstrument")
    )
    app_name: str = field(
        default_factory=lambda: os.environ.get("CS_AIDR_APP_NAME", "AIDR Auto-Instrument Agent")
    )
    user_id: str = field(
        default_factory=lambda: os.environ.get("CS_AIDR_USER_ID", os.environ.get("USER", "unknown"))
    )
    mode: str = field(default_factory=lambda: os.environ.get("CS_AIDR_MODE", "enforce"))
    log_level: str = field(
        default_factory=lambda: os.environ.get("CS_AIDR_LOG_LEVEL", "info")
    )
    timeout: float = field(
        default_factory=lambda: float(os.environ.get("CS_AIDR_TIMEOUT", "10"))
    )

    def validate(self) -> list[str]:
        """Return a list of configuration errors, empty if valid."""
        errors = []
        if not self.base_url:
            errors.append(
                "CS_AIDR_BASE_URL or CS_AIDR_BASE_URL_TEMPLATE must be set"
            )
        if not self.token:
            errors.append("CS_AIDR_TOKEN must be set")
        if self.mode not in ("enforce", "monitor", "dry-run"):
            errors.append(
                f"CS_AIDR_MODE must be 'enforce', 'monitor', or 'dry-run', got '{self.mode}'"
            )
        return errors
