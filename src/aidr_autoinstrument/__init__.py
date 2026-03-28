"""
CrowdStrike AIDR Auto-Instrumentation Agent

Zero-code-change security instrumentation for AI SDK calls.
Automatically intercepts OpenAI and Anthropic API calls and routes them
through CrowdStrike AIDR for threat detection, policy enforcement,
and sensitive data protection.

Built on OpenTelemetry's instrumentation framework, this agent provides
both AIDR security enforcement AND standard OTel observability with
gen_ai.* semantic conventions.

Usage:
    # Via CLI wrapper (recommended):
    aidr-instrument python my_app.py

    # Via OTel auto-instrumentation:
    opentelemetry-instrument python my_app.py

    # Via import (explicit):
    import aidr_autoinstrument
    aidr_autoinstrument.activate()
"""

from __future__ import annotations

import logging

from aidr_autoinstrument._config import AIDRConfig

__version__ = "0.1.0"
__all__ = ["activate", "deactivate", "is_active", "AIDRConfig"]

logger = logging.getLogger("aidr.autoinstrument")

_instrumentor_instance = None
_is_active = False


def activate(config: AIDRConfig | None = None) -> None:
    """Activate AIDR auto-instrumentation for all supported AI SDKs.

    Args:
        config: Optional configuration. If not provided, reads from
                environment variables (CS_AIDR_BASE_URL, CS_AIDR_TOKEN, etc.)
    """
    global _instrumentor_instance, _is_active

    if _is_active:
        logger.warning("AIDR auto-instrumentation is already active")
        return

    config = config or AIDRConfig()

    # Validate config (allow dry-run without credentials)
    errors = config.validate()
    if errors and config.mode != "dry-run":
        for err in errors:
            logger.error("AIDR config error: %s", err)
        logger.error("AIDR auto-instrumentation NOT activated")
        return

    # Configure logging
    log_level = getattr(logging, config.log_level.upper(), logging.INFO)
    root_logger = logging.getLogger("aidr.autoinstrument")
    root_logger.setLevel(log_level)
    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                "[%(asctime)s] %(name)s %(levelname)s: %(message)s",
                datefmt="%H:%M:%S",
            )
        )
        root_logger.addHandler(handler)

    # Instrument
    from aidr_autoinstrument._instrumentor import AIDRInstrumentor

    _instrumentor_instance = AIDRInstrumentor()
    _instrumentor_instance.instrument(config=config)
    _is_active = True


def deactivate() -> None:
    """Deactivate AIDR auto-instrumentation and restore original SDK methods."""
    global _instrumentor_instance, _is_active

    if _instrumentor_instance:
        _instrumentor_instance.uninstrument()
        _instrumentor_instance = None
    _is_active = False


def is_active() -> bool:
    """Return whether AIDR auto-instrumentation is currently active."""
    return _is_active
