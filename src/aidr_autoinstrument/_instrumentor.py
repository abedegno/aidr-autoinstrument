"""OTel BaseInstrumentor subclass for AIDR auto-instrumentation.

This is the main orchestrator. It inherits from OpenTelemetry's
BaseInstrumentor and applies wrapt patches to OpenAI and Anthropic
SDK methods, injecting inline AIDR guard calls.

Can be activated via:
  1. OTel auto-discovery: opentelemetry-instrument python app.py
  2. Programmatic: AIDRInstrumentor().instrument()
  3. CLI wrapper: aidr-instrument python app.py
  4. Direct import: import aidr_autoinstrument; aidr_autoinstrument.activate()
"""

from __future__ import annotations

import logging
from typing import Any, Collection

from aidr_autoinstrument._config import AIDRConfig
from aidr_autoinstrument._guard import AIDRGuard

logger = logging.getLogger("aidr.autoinstrument.instrumentor")

# Module paths for wrapt patching (verified against installed SDKs)
_OPENAI_MODULE = "openai.resources.chat.completions.completions"
_ANTHROPIC_MODULE = "anthropic.resources.messages.messages"

# Try to import OTel BaseInstrumentor; fall back to a minimal stub
try:
    from opentelemetry.instrumentation.instrumentor import BaseInstrumentor

    _HAS_OTEL_INSTRUMENTOR = True
except ImportError:
    _HAS_OTEL_INSTRUMENTOR = False

    class BaseInstrumentor:  # type: ignore[no-redef]
        """Minimal stub when OTel is not installed."""

        _is_instrumented = False

        def instrumentation_dependencies(self) -> Collection[str]:
            return []

        def instrument(self, **kwargs: Any) -> None:
            if not self._is_instrumented:
                self._instrument(**kwargs)
                self._is_instrumented = True

        def uninstrument(self, **kwargs: Any) -> None:
            if self._is_instrumented:
                self._uninstrument(**kwargs)
                self._is_instrumented = False

        def _instrument(self, **kwargs: Any) -> None:
            raise NotImplementedError

        def _uninstrument(self, **kwargs: Any) -> None:
            raise NotImplementedError


def _sdk_available(module_path: str) -> bool:
    """Check if an SDK module can be imported."""
    try:
        __import__(module_path)
        return True
    except ImportError:
        return False


class AIDRInstrumentor(BaseInstrumentor):
    """OpenTelemetry instrumentor that adds AIDR security enforcement.

    Wraps OpenAI and Anthropic SDK chat completion methods to:
    1. Guard inputs before they reach the AI model
    2. Guard outputs before they reach the application
    3. Record gen_ai.* OTel spans for observability
    """

    _guard: AIDRGuard | None = None
    _config: AIDRConfig | None = None

    def instrumentation_dependencies(self) -> Collection[str]:
        # At least one of these should be installed
        return []

    def _instrument(self, **kwargs: Any) -> None:
        config = kwargs.get("config") or AIDRConfig()
        self._config = config
        self._guard = AIDRGuard(config)
        self._patched = []

        try:
            from wrapt import wrap_function_wrapper
        except ImportError:
            logger.error(
                "wrapt package not installed. "
                "Install with: pip install wrapt"
            )
            return

        # --- Patch OpenAI ---
        if _sdk_available(_OPENAI_MODULE):
            from aidr_autoinstrument._openai_wrapper import (
                make_openai_async_wrapper,
                make_openai_sync_wrapper,
            )

            sync_wrapper = make_openai_sync_wrapper(self._guard, config)
            async_wrapper = make_openai_async_wrapper(self._guard, config)

            wrap_function_wrapper(
                _OPENAI_MODULE, "Completions.create", sync_wrapper
            )
            self._patched.append((_OPENAI_MODULE, "Completions.create"))

            wrap_function_wrapper(
                _OPENAI_MODULE, "AsyncCompletions.create", async_wrapper
            )
            self._patched.append((_OPENAI_MODULE, "AsyncCompletions.create"))

            logger.info("OpenAI SDK instrumented with AIDR guard")
        else:
            logger.debug("OpenAI SDK not available, skipping")

        # --- Patch Anthropic ---
        if _sdk_available(_ANTHROPIC_MODULE):
            from aidr_autoinstrument._anthropic_wrapper import (
                make_anthropic_async_wrapper,
                make_anthropic_sync_wrapper,
            )

            sync_wrapper = make_anthropic_sync_wrapper(self._guard, config)
            async_wrapper = make_anthropic_async_wrapper(self._guard, config)

            wrap_function_wrapper(
                _ANTHROPIC_MODULE, "Messages.create", sync_wrapper
            )
            self._patched.append((_ANTHROPIC_MODULE, "Messages.create"))

            wrap_function_wrapper(
                _ANTHROPIC_MODULE, "AsyncMessages.create", async_wrapper
            )
            self._patched.append((_ANTHROPIC_MODULE, "AsyncMessages.create"))

            logger.info("Anthropic SDK instrumented with AIDR guard")
        else:
            logger.debug("Anthropic SDK not available, skipping")

        if not self._patched:
            logger.warning(
                "No supported AI SDKs found (openai, anthropic). "
                "Nothing to instrument."
            )
        else:
            logger.info(
                "AIDR auto-instrumentation active (mode=%s, targets=%s)",
                config.mode,
                [f"{m}.{c}" for m, c in self._patched],
            )

    def _uninstrument(self, **kwargs: Any) -> None:
        """Remove all applied patches."""
        for module_path, class_method in self._patched:
            try:
                import importlib

                mod = importlib.import_module(module_path)
                parts = class_method.split(".")
                parent = mod
                for part in parts[:-1]:
                    parent = getattr(parent, part)
                attr_name = parts[-1]
                original = getattr(parent, attr_name)
                # wrapt stores the original as __wrapped__
                if hasattr(original, "__wrapped__"):
                    setattr(parent, attr_name, original.__wrapped__)
                    logger.debug("Unpatched %s.%s", module_path, class_method)
            except Exception:
                logger.debug(
                    "Could not unpatch %s.%s", module_path, class_method,
                    exc_info=True,
                )

        self._patched.clear()
        logger.info("AIDR auto-instrumentation deactivated")
