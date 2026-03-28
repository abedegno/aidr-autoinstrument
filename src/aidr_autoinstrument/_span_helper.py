"""OTel span helpers using GenAI semantic conventions.

Creates spans with gen_ai.* attributes for observability.
Gracefully no-ops if OpenTelemetry is not installed.
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from typing import Any, Generator

logger = logging.getLogger("aidr.autoinstrument.otel")

# Attempt to import OTel — if not available, use no-op stubs
try:
    from opentelemetry import trace
    from opentelemetry.trace import StatusCode

    _HAS_OTEL = True
except ImportError:
    _HAS_OTEL = False

# GenAI semantic convention attribute names
_ATTR_OPERATION = "gen_ai.operation.name"
_ATTR_SYSTEM = "gen_ai.system"
_ATTR_MODEL = "gen_ai.request.model"
_ATTR_INPUT_MESSAGES = "gen_ai.input.messages"
_ATTR_OUTPUT_MESSAGES = "gen_ai.output.messages"
_ATTR_FINISH_REASONS = "gen_ai.response.finish_reasons"

_TRACER_NAME = "aidr.autoinstrument"
_TRACER_VERSION = "0.1.0"


def _get_tracer() -> Any:
    """Return an OTel tracer, or None if OTel is not available."""
    if not _HAS_OTEL:
        return None
    return trace.get_tracer(_TRACER_NAME, _TRACER_VERSION)


@contextmanager
def gen_ai_span(
    *,
    provider: str,
    model: str,
    messages: list[dict[str, str]] | None = None,
) -> Generator[Any, None, None]:
    """Context manager that creates a gen_ai.chat span.

    If OTel is not installed, yields None and does nothing.
    """
    tracer = _get_tracer()
    if tracer is None:
        yield None
        return

    with tracer.start_as_current_span("gen_ai.chat") as span:
        span.set_attribute(_ATTR_OPERATION, "chat")
        span.set_attribute(_ATTR_SYSTEM, provider)
        span.set_attribute(_ATTR_MODEL, model)

        if messages:
            # Only record if content capture is desired
            try:
                span.set_attribute(
                    _ATTR_INPUT_MESSAGES, json.dumps(messages, default=str)
                )
            except Exception:
                pass

        yield span


def record_response_in_span(
    span: Any,
    *,
    content: str | None = None,
    finish_reason: str | None = None,
    blocked: bool = False,
) -> None:
    """Record response attributes on a gen_ai span."""
    if span is None or not _HAS_OTEL:
        return

    try:
        if content:
            span.set_attribute(
                _ATTR_OUTPUT_MESSAGES,
                json.dumps([{"role": "assistant", "content": content}]),
            )
        if finish_reason:
            span.set_attribute(_ATTR_FINISH_REASONS, [finish_reason])
        if blocked:
            span.set_attribute(_ATTR_FINISH_REASONS, ["aidr_content_filter"])
            span.set_status(StatusCode.ERROR, "Blocked by AIDR policy")
    except Exception:
        logger.debug("Failed to record response in span", exc_info=True)
