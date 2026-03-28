"""OpenAI SDK wrapt wrapper functions for AIDR guard integration.

Wraps openai.resources.chat.completions.completions.Completions.create
(and the async variant) to inject AIDR input/output guard calls.
"""

from __future__ import annotations

import logging
from typing import Any

from aidr_autoinstrument._config import AIDRConfig
from aidr_autoinstrument._exceptions import AIDRBlockedError
from aidr_autoinstrument._guard import AIDRGuard
from aidr_autoinstrument._normalizer import normalize_openai_messages
from aidr_autoinstrument._span_helper import gen_ai_span, record_response_in_span

logger = logging.getLogger("aidr.autoinstrument.openai")


def make_openai_sync_wrapper(
    guard: AIDRGuard, config: AIDRConfig
) -> Any:
    """Create a wrapt-compatible sync wrapper for Completions.create."""

    def wrapper(wrapped: Any, instance: Any, args: tuple, kwargs: dict) -> Any:
        messages = list(kwargs.get("messages") or [])
        model = str(kwargs.get("model", "unknown"))
        is_stream = bool(kwargs.get("stream", False))

        # --- INPUT GUARD ---
        normalized = normalize_openai_messages(messages)
        input_result = guard.check(
            messages=normalized,
            event_type="input",
            model=model,
            llm_provider="openai",
        )

        if input_result and config.mode == "enforce":
            if input_result.blocked:
                raise AIDRBlockedError(input_result.summary, input_result.detectors)
            if input_result.transformed and input_result.guard_output:
                kwargs["messages"] = input_result.guard_output["messages"]
                logger.info("Input transformed by AIDR (sensitive data redacted)")

        # --- OTel SPAN + ORIGINAL CALL + OUTPUT GUARD ---
        # Output guard must be inside the span context so attributes are recorded
        with gen_ai_span(provider="openai", model=model, messages=normalized) as span:
            response = wrapped(*args, **kwargs)

            # --- OUTPUT GUARD (non-streaming only) ---
            if is_stream:
                logger.debug("Streaming response: output guard skipped (POC limitation)")
            else:
                try:
                    content = response.choices[0].message.content
                    if content:
                        output_messages = normalized + [
                            {"role": "assistant", "content": content}
                        ]
                        output_result = guard.check(
                            messages=output_messages,
                            event_type="output",
                            model=model,
                            llm_provider="openai",
                        )

                        if output_result and config.mode == "enforce":
                            if output_result.blocked:
                                record_response_in_span(span, blocked=True)
                                raise AIDRBlockedError(
                                    output_result.summary, output_result.detectors
                                )
                            if output_result.transformed and output_result.guard_output:
                                transformed_msgs = output_result.guard_output["messages"]
                                response.choices[0].message.content = transformed_msgs[-1][
                                    "content"
                                ]
                                logger.info("Output transformed by AIDR (sensitive data redacted)")

                        record_response_in_span(span, content=response.choices[0].message.content)
                except (IndexError, AttributeError, KeyError):
                    logger.debug("Could not extract response content for output guard")

        return response

    return wrapper


def make_openai_async_wrapper(
    guard: AIDRGuard, config: AIDRConfig
) -> Any:
    """Create a wrapt-compatible async wrapper for AsyncCompletions.create."""

    async def wrapper(wrapped: Any, instance: Any, args: tuple, kwargs: dict) -> Any:
        messages = list(kwargs.get("messages") or [])
        model = str(kwargs.get("model", "unknown"))
        is_stream = bool(kwargs.get("stream", False))

        # --- INPUT GUARD (sync — brief call, acceptable in async context for POC) ---
        normalized = normalize_openai_messages(messages)
        input_result = guard.check(
            messages=normalized,
            event_type="input",
            model=model,
            llm_provider="openai",
        )

        if input_result and config.mode == "enforce":
            if input_result.blocked:
                raise AIDRBlockedError(input_result.summary, input_result.detectors)
            if input_result.transformed and input_result.guard_output:
                kwargs["messages"] = input_result.guard_output["messages"]

        # --- OTel SPAN + ORIGINAL CALL + OUTPUT GUARD ---
        with gen_ai_span(provider="openai", model=model, messages=normalized) as span:
            response = await wrapped(*args, **kwargs)

            # --- OUTPUT GUARD (non-streaming only) ---
            if not is_stream:
                try:
                    content = response.choices[0].message.content
                    if content:
                        output_messages = normalized + [
                            {"role": "assistant", "content": content}
                        ]
                        output_result = guard.check(
                            messages=output_messages,
                            event_type="output",
                            model=model,
                            llm_provider="openai",
                        )

                        if output_result and config.mode == "enforce":
                            if output_result.blocked:
                                record_response_in_span(span, blocked=True)
                                raise AIDRBlockedError(
                                    output_result.summary, output_result.detectors
                                )
                            if output_result.transformed and output_result.guard_output:
                                transformed_msgs = output_result.guard_output["messages"]
                                response.choices[0].message.content = transformed_msgs[-1][
                                    "content"
                                ]

                        record_response_in_span(span, content=response.choices[0].message.content)
                except (IndexError, AttributeError, KeyError):
                    logger.debug("Could not extract response content for output guard")

        return response

    return wrapper
