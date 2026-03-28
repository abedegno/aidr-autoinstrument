"""Anthropic SDK wrapt wrapper functions for AIDR guard integration.

Wraps anthropic.resources.messages.messages.Messages.create
(and the async variant) to inject AIDR input/output guard calls.

Key difference from OpenAI: Anthropic uses a separate `system` kwarg
and content blocks instead of plain strings. The normalizer handles
conversion to/from AIDR's expected OpenAI Chat Completions format.
"""

from __future__ import annotations

import logging
from typing import Any

from aidr_autoinstrument._config import AIDRConfig
from aidr_autoinstrument._exceptions import AIDRBlockedError
from aidr_autoinstrument._guard import AIDRGuard
from aidr_autoinstrument._normalizer import (
    extract_anthropic_response_text,
    normalize_anthropic_messages,
)
from aidr_autoinstrument._span_helper import gen_ai_span, record_response_in_span

logger = logging.getLogger("aidr.autoinstrument.anthropic")


def make_anthropic_sync_wrapper(
    guard: AIDRGuard, config: AIDRConfig
) -> Any:
    """Create a wrapt-compatible sync wrapper for Messages.create."""

    def wrapper(wrapped: Any, instance: Any, args: tuple, kwargs: dict) -> Any:
        model = str(kwargs.get("model", "unknown"))
        is_stream = bool(kwargs.get("stream", False))

        # --- INPUT GUARD ---
        # Normalize: extract system kwarg + messages → OpenAI format
        normalized = normalize_anthropic_messages(kwargs)
        input_result = guard.check(
            messages=normalized,
            event_type="input",
            model=model,
            llm_provider="anthropic",
        )

        if input_result and config.mode == "enforce":
            if input_result.blocked:
                raise AIDRBlockedError(input_result.summary, input_result.detectors)
            if input_result.transformed and input_result.guard_output:
                _apply_transformed_input(kwargs, input_result.guard_output["messages"])
                logger.info("Input transformed by AIDR (sensitive data redacted)")

        # --- OTel SPAN + ORIGINAL CALL + OUTPUT GUARD ---
        # Output guard must be inside the span context so attributes are recorded
        with gen_ai_span(
            provider="anthropic", model=model, messages=normalized
        ) as span:
            response = wrapped(*args, **kwargs)

            # --- OUTPUT GUARD (non-streaming only) ---
            if is_stream:
                logger.debug("Streaming response: output guard skipped (POC limitation)")
            else:
                try:
                    content = extract_anthropic_response_text(response)
                    if content:
                        output_messages = normalized + [
                            {"role": "assistant", "content": content}
                        ]
                        output_result = guard.check(
                            messages=output_messages,
                            event_type="output",
                            model=model,
                            llm_provider="anthropic",
                        )

                        if output_result and config.mode == "enforce":
                            if output_result.blocked:
                                record_response_in_span(span, blocked=True)
                                raise AIDRBlockedError(
                                    output_result.summary, output_result.detectors
                                )
                            if output_result.transformed and output_result.guard_output:
                                transformed_msgs = output_result.guard_output["messages"]
                                new_content = transformed_msgs[-1]["content"]
                                _mutate_anthropic_response(response, new_content)
                                logger.info(
                                    "Output transformed by AIDR (sensitive data redacted)"
                                )

                        record_response_in_span(
                            span, content=extract_anthropic_response_text(response)
                        )
                except (IndexError, AttributeError, KeyError):
                    logger.debug("Could not extract response content for output guard")

        return response

    return wrapper


def make_anthropic_async_wrapper(
    guard: AIDRGuard, config: AIDRConfig
) -> Any:
    """Create a wrapt-compatible async wrapper for AsyncMessages.create."""

    async def wrapper(wrapped: Any, instance: Any, args: tuple, kwargs: dict) -> Any:
        model = str(kwargs.get("model", "unknown"))
        is_stream = bool(kwargs.get("stream", False))

        # --- INPUT GUARD ---
        normalized = normalize_anthropic_messages(kwargs)
        input_result = guard.check(
            messages=normalized,
            event_type="input",
            model=model,
            llm_provider="anthropic",
        )

        if input_result and config.mode == "enforce":
            if input_result.blocked:
                raise AIDRBlockedError(input_result.summary, input_result.detectors)
            if input_result.transformed and input_result.guard_output:
                _apply_transformed_input(kwargs, input_result.guard_output["messages"])

        # --- OTel SPAN + ORIGINAL CALL + OUTPUT GUARD ---
        with gen_ai_span(
            provider="anthropic", model=model, messages=normalized
        ) as span:
            response = await wrapped(*args, **kwargs)

            # --- OUTPUT GUARD (non-streaming only) ---
            if not is_stream:
                try:
                    content = extract_anthropic_response_text(response)
                    if content:
                        output_messages = normalized + [
                            {"role": "assistant", "content": content}
                        ]
                        output_result = guard.check(
                            messages=output_messages,
                            event_type="output",
                            model=model,
                            llm_provider="anthropic",
                        )

                        if output_result and config.mode == "enforce":
                            if output_result.blocked:
                                record_response_in_span(span, blocked=True)
                                raise AIDRBlockedError(
                                    output_result.summary, output_result.detectors
                                )
                            if output_result.transformed and output_result.guard_output:
                                transformed_msgs = output_result.guard_output["messages"]
                                new_content = transformed_msgs[-1]["content"]
                                _mutate_anthropic_response(response, new_content)

                        record_response_in_span(
                            span, content=extract_anthropic_response_text(response)
                        )
                except (IndexError, AttributeError, KeyError):
                    logger.debug("Could not extract response content for output guard")

        return response

    return wrapper


def _apply_transformed_input(
    kwargs: dict[str, Any], transformed_messages: list[dict[str, str]]
) -> None:
    """Apply AIDR-transformed messages back to Anthropic kwargs format.

    If the first transformed message is role=system, put it back in the
    system kwarg. The rest go into messages.
    """
    if not transformed_messages:
        return

    if transformed_messages[0].get("role") == "system":
        kwargs["system"] = transformed_messages[0]["content"]
        kwargs["messages"] = [
            {"role": m["role"], "content": m["content"]}
            for m in transformed_messages[1:]
        ]
    else:
        kwargs["messages"] = [
            {"role": m["role"], "content": m["content"]}
            for m in transformed_messages
        ]


def _mutate_anthropic_response(response: Any, new_content: str) -> None:
    """Replace the text content in an Anthropic Message response.

    Anthropic responses have: response.content = [ContentBlock(text="...")]
    """
    content_blocks = getattr(response, "content", [])
    if content_blocks and len(content_blocks) > 0:
        first_block = content_blocks[0]
        if hasattr(first_block, "text"):
            # Pydantic model — try direct assignment
            try:
                first_block.text = new_content
            except (AttributeError, TypeError):
                # Frozen model — use model_copy if available
                if hasattr(first_block, "model_copy"):
                    content_blocks[0] = first_block.model_copy(
                        update={"text": new_content}
                    )
