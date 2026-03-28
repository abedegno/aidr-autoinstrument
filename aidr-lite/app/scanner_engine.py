"""Scanner engine — orchestrates detectors based on policy configuration."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from app.config import PolicyConfig
from app.detectors.base import BaseDetector, DetectorResult

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Scan result
# ---------------------------------------------------------------------------

@dataclass
class ScanResult:
    """Aggregated result from running all enabled detectors."""

    blocked: bool = False
    transformed: bool = False
    guard_output_text: str | None = None
    detectors: dict[str, dict] = field(default_factory=dict)
    summary_parts: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Detector ordering
# ---------------------------------------------------------------------------

# 1. Blockers run first (can short-circuit)
# 2. Redactors mutate text
# 3. Reporters only observe
_DETECTOR_ORDER: list[str] = [
    "malicious_prompt",
    "confidential_and_pii_entity",
    "secret_and_key_entity",
    "custom_entity",
    "malicious_entity",
    "topic",
    "language",
    "code",
    "competitors",
    "emoji",
]

# Map policy detector names to (module, class) pairs
_DETECTOR_REGISTRY: dict[str, tuple[str, str]] = {
    "malicious_prompt": ("app.detectors.malicious_prompt", "MaliciousPromptDetector"),
    "confidential_and_pii_entity": ("app.detectors.pii", "PIIDetector"),
    "secret_and_key_entity": ("app.detectors.secrets", "SecretsDetector"),
    "custom_entity": ("app.detectors.custom_entity", "CustomEntityDetector"),
    "malicious_entity": ("app.detectors.malicious_entity", "MaliciousEntityDetector"),
    "topic": ("app.detectors.topic", "TopicDetector"),
    "language": ("app.detectors.language", "LanguageDetector"),
    "code": ("app.detectors.code", "CodeDetector"),
    "competitors": ("app.detectors.competitors", "CompetitorsDetector"),
    "emoji": ("app.detectors.emoji_detector", "EmojiDetector"),
}


def _make_detector(
    name: str, config: dict[str, Any], **kwargs: Any
) -> BaseDetector | None:
    """Dynamically instantiate a detector by policy name."""
    entry = _DETECTOR_REGISTRY.get(name)
    if entry is None:
        logger.debug("No implementation for detector '%s' — skipping", name)
        return None

    module_path, class_name = entry
    try:
        import importlib

        mod = importlib.import_module(module_path)
        cls = getattr(mod, class_name)
        return cls(config, **kwargs)
    except Exception as exc:
        logger.warning("Failed to instantiate detector '%s': %s", name, exc)
        return None


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

class ScannerEngine:
    """Orchestrates all enabled detectors according to the policy."""

    def __init__(self, policy: PolicyConfig) -> None:
        self._policy = policy
        # ALL detectors initialized once at startup
        self._detectors: list[tuple[str, BaseDetector]] = []

        for det_name in _DETECTOR_ORDER:
            det_cfg = policy.detectors.get(det_name)
            if det_cfg is None or not det_cfg.enabled:
                continue

            cfg_dict = det_cfg.model_dump()
            detector = _make_detector(det_name, cfg_dict)
            if detector is not None:
                self._detectors.append((det_name, detector))
                logger.info("Loaded detector: %s (action=%s)", det_name, det_cfg.action)

    # -----------------------------------------------------------------------
    # Full scan (all messages concatenated)
    # -----------------------------------------------------------------------

    def scan(
        self,
        text: str,
        event_type: str,
        vault_id: str,
        vault: Any,
    ) -> ScanResult:
        """Run all enabled detectors on *text* and return aggregated result."""
        result = ScanResult()
        current_text = text

        for det_name, detector in self._detectors:
            # malicious_entity only runs on output
            if det_name == "malicious_entity" and event_type != "output":
                continue

            # Swap vault for PII detector before scanning
            if det_name == "confidential_and_pii_entity" and vault is not None:
                detector.set_vault(vault)

            try:
                det_result: DetectorResult = detector.scan(current_text)
            except Exception as exc:
                logger.error("Detector '%s' raised: %s", det_name, exc)
                result.detectors[det_name] = {"detected": False, "data": None}
                continue

            result.detectors[det_name] = {
                "detected": det_result.detected,
                "data": det_result.data,
            }

            if not det_result.detected:
                continue

            # --- blocking ---
            if detector.can_block:
                result.blocked = True
                action_label = "blocked" if not self._policy.report_only else "reported"
                result.summary_parts.append(
                    f"{det_name}: {action_label}"
                )
                if not self._policy.report_only:
                    break  # short-circuit

            # --- redacting ---
            elif detector.can_redact and det_result.sanitized_text:
                result.transformed = True
                current_text = det_result.sanitized_text
                result.guard_output_text = current_text
                result.summary_parts.append(f"{det_name}: redacted")

            # --- reporting ---
            else:
                result.summary_parts.append(f"{det_name}: detected")

        return result

    # -----------------------------------------------------------------------
    # Per-message scan (for rebuilding individual messages)
    # -----------------------------------------------------------------------

    def scan_single(
        self,
        text: str,
        vault_id: str,
        vault: Any,
    ) -> ScanResult:
        """Scan a single message through redacting detectors only.

        Used to rebuild individual messages with PII/secrets redacted while
        reusing the same vault (so unredact works across all messages).
        """
        result = ScanResult()
        current_text = text

        for det_name, detector in self._detectors:
            if not detector.can_redact:
                continue

            # Swap vault for PII detector before scanning
            if det_name == "confidential_and_pii_entity" and vault is not None:
                detector.set_vault(vault)

            try:
                det_result = detector.scan(current_text)
            except Exception as exc:
                logger.error("Detector '%s' raised: %s", det_name, exc)
                continue

            if det_result.detected and det_result.sanitized_text:
                result.transformed = True
                current_text = det_result.sanitized_text
                result.guard_output_text = current_text

        if not result.transformed:
            result.guard_output_text = text

        return result
