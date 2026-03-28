"""Message format normalization between AI SDKs and AIDR.

AIDR expects OpenAI Chat Completions format. This module converts
Anthropic's message format (separate system kwarg, content blocks)
to and from that canonical form.
"""

from __future__ import annotations

from typing import Any


def normalize_openai_messages(
    messages: Any,
) -> list[dict[str, str]]:
    """Pass-through for OpenAI messages — already in the right format.

    Ensures each message is a plain dict with role and content strings,
    handling edge cases like content being a list of content parts.
    """
    normalized = []
    for msg in messages:
        if isinstance(msg, dict):
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if isinstance(content, list):
                # Multi-part content (e.g., vision) — extract text parts
                text_parts = [
                    p.get("text", "")
                    for p in content
                    if isinstance(p, dict) and p.get("type") == "text"
                ]
                content = " ".join(text_parts)
            normalized.append({"role": str(role), "content": str(content or "")})
        else:
            # Pydantic model or similar — try attribute access
            role = getattr(msg, "role", "user")
            content = getattr(msg, "content", "")
            if isinstance(content, list):
                text_parts = []
                for p in content:
                    if isinstance(p, dict):
                        text_parts.append(p.get("text", ""))
                    elif hasattr(p, "text"):
                        text_parts.append(str(p.text))
                content = " ".join(text_parts)
            normalized.append({"role": str(role), "content": str(content or "")})
    return normalized


def normalize_anthropic_messages(
    kwargs: dict[str, Any],
) -> list[dict[str, str]]:
    """Convert Anthropic create() kwargs to AIDR-compatible message list.

    Handles:
    - system kwarg (str or list of content blocks) → prepended as system message
    - messages with content as str or list of content blocks → flattened to str
    """
    normalized: list[dict[str, str]] = []

    # Extract system prompt (Anthropic passes it separately)
    system = kwargs.get("system")
    if system:
        if isinstance(system, str):
            normalized.append({"role": "system", "content": system})
        elif isinstance(system, list):
            # List of TextBlockParam: [{"type": "text", "text": "..."}]
            text_parts = []
            for block in system:
                if isinstance(block, dict):
                    text_parts.append(block.get("text", ""))
                elif hasattr(block, "text"):
                    text_parts.append(str(block.text))
            normalized.append({"role": "system", "content": " ".join(text_parts)})

    # Extract conversation messages
    messages = kwargs.get("messages", [])
    for msg in messages:
        if isinstance(msg, dict):
            role = msg.get("role", "user")
            content = msg.get("content", "")
        else:
            role = getattr(msg, "role", "user")
            content = getattr(msg, "content", "")

        # Anthropic content can be a list of content blocks
        if isinstance(content, list):
            text_parts = []
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        text_parts.append(block.get("text", ""))
                elif hasattr(block, "text"):
                    text_parts.append(str(block.text))
            content = " ".join(text_parts)

        normalized.append({"role": str(role), "content": str(content or "")})

    return normalized


def extract_anthropic_response_text(response: Any) -> str:
    """Extract text content from an Anthropic Message response.

    Anthropic responses have: response.content = [ContentBlock(type="text", text="...")]
    """
    content = getattr(response, "content", [])
    if isinstance(content, list):
        text_parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
            elif hasattr(block, "text"):
                text_parts.append(str(block.text))
        return " ".join(text_parts)
    return str(content)
