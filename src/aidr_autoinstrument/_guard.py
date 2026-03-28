"""Fail-open wrapper around the official crowdstrike-aidr SDK.

Provides a simplified interface for the instrumentor wrappers and adds:
- Fail-open semantics (AIDR errors never break the AI call)
- Mode-aware behavior (enforce / monitor / dry-run)
- Structured logging of guard decisions
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from aidr_autoinstrument._config import AIDRConfig

logger = logging.getLogger("aidr.autoinstrument.guard")


@dataclass
class GuardResult:
    """Parsed result from an AIDR guard call."""

    blocked: bool = False
    transformed: bool = False
    guard_output: dict[str, Any] | None = None
    detectors: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    latency_ms: float = 0.0

    @property
    def has_detections(self) -> bool:
        return any(
            isinstance(d, dict) and d.get("detected", False)
            for d in self.detectors.values()
        )


class AIDRGuard:
    """Wraps the crowdstrike-aidr AIGuard client with fail-open semantics.

    In dry-run mode, no calls are made to AIDR.
    In monitor mode, calls are made but results are logged, not enforced.
    In enforce mode, calls are made and results drive blocking/transformation.

    On any error (timeout, network, auth), logs a warning and returns None
    so the original AI call proceeds unimpeded.
    """

    def __init__(self, config: AIDRConfig) -> None:
        self._config = config
        self._client = None

        if config.mode != "dry-run":
            try:
                from crowdstrike_aidr import AIGuard

                self._client = AIGuard(
                    base_url_template=config.base_url.replace(
                        "/aiguard", "/{SERVICE_NAME}"
                    )
                    if "/aiguard" in config.base_url
                    else config.base_url,
                    token=config.token,
                    timeout=config.timeout,
                )
                logger.debug("AIGuard client initialized (base_url=%s)", config.base_url)
            except ImportError:
                logger.error(
                    "crowdstrike-aidr package not installed. "
                    "Install with: pip install crowdstrike-aidr"
                )
            except Exception:
                logger.exception("Failed to initialize AIGuard client")

    def check(
        self,
        *,
        messages: list[dict[str, str]],
        event_type: str = "input",
        model: str = "",
        llm_provider: str = "",
    ) -> GuardResult | None:
        """Send messages to AIDR for policy evaluation.

        Returns GuardResult on success, None on failure or dry-run (fail-open).
        """
        if self._config.mode == "dry-run":
            logger.debug(
                "[dry-run] Would guard %s (%d messages, model=%s, provider=%s)",
                event_type, len(messages), model, llm_provider,
            )
            return None

        if self._client is None:
            logger.debug("No AIGuard client available, skipping guard")
            return None

        t0 = time.monotonic()
        try:
            from crowdstrike_aidr.models.ai_guard import ExtraInfo

            response = self._client.guard_chat_completions(
                event_type=event_type,
                guard_input={"messages": messages},
                app_id=self._config.app_id,
                user_id=self._config.user_id,
                llm_provider=llm_provider,
                model=model,
                extra_info=ExtraInfo(
                    app_name=self._config.app_name,
                    user_name=self._config.user_id,
                ),
            )
            latency = (time.monotonic() - t0) * 1000

            # Parse the response — the SDK returns a pydantic model
            result_data = response.result if hasattr(response, "result") else {}
            raw = (
                result_data.model_dump()
                if hasattr(result_data, "model_dump")
                else (result_data or {})
            )

            guard_result = GuardResult(
                blocked=raw.get("blocked", False),
                transformed=raw.get("transformed", False),
                guard_output=raw.get("guard_output"),
                detectors=raw.get("detectors") or {},
                summary=getattr(response, "summary", "") or "",
                latency_ms=latency,
            )

            # Log the decision
            if guard_result.blocked:
                logger.warning(
                    "AIDR BLOCKED %s (%.0fms): %s",
                    event_type, latency, guard_result.summary,
                )
            elif guard_result.has_detections:
                logger.info(
                    "AIDR detections on %s (%.0fms): %s",
                    event_type, latency, guard_result.summary,
                )
            else:
                logger.debug(
                    "AIDR %s clean (%.0fms)", event_type, latency
                )

            return guard_result

        except Exception:
            latency = (time.monotonic() - t0) * 1000
            logger.warning(
                "AIDR guard call failed for %s after %.0fms — failing open",
                event_type, latency, exc_info=True,
            )
            return None
