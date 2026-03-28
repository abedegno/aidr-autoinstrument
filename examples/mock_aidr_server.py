"""AIDR-compatible API server powered by LLM Guard open-source detectors.

Implements the /v1/guard_chat_completions endpoint with real ML-based
detection using LLM Guard (github.com/protectai/llm-guard):
- Prompt injection → PromptInjection scanner (DeBERTa model)
- PII detection/redaction → Anonymize scanner (NER + regex)
- Toxicity → Toxicity scanner (RoBERTa model)

The API contract matches CrowdStrike AIDR's guard_chat_completions
endpoint, so the auto-instrumentation agent works identically against
this server or a real AIDR instance.

Usage:
    # Start the server (first run downloads ~500MB of models):
    python examples/mock_aidr_server.py

    # Then run the demo:
    CS_AIDR_BASE_URL=http://localhost:8089 \
    CS_AIDR_TOKEN=pts_demo_token \
    aidr-instrument python examples/demo_e2e.py

Requires: pip install llm-guard (Python 3.12, not 3.14)
"""

from __future__ import annotations

import json
import logging
import sys
import time
from http.server import HTTPServer, BaseHTTPRequestHandler

PORT = 8089

# Suppress noisy debug logs from LLM Guard internals
logging.basicConfig(level=logging.WARNING)
for name in ["transformers", "presidio", "spacy", "structlog"]:
    logging.getLogger(name).setLevel(logging.WARNING)

# --- Load LLM Guard scanners at startup ---
print("Loading LLM Guard models (first run downloads ~500MB)...")
t0 = time.monotonic()

from llm_guard.input_scanners import Anonymize, PromptInjection, Toxicity
from llm_guard.vault import Vault

vault = Vault()
scanner_pi = PromptInjection(threshold=0.9)
scanner_anon = Anonymize(vault=vault)
scanner_tox = Toxicity(threshold=0.7)

load_time = time.monotonic() - t0
print(f"Models loaded in {load_time:.1f}s")
print()


def run_scanners(text: str) -> dict:
    """Run all LLM Guard scanners on input text.

    Returns a dict with detection results in AIDR-compatible format.
    """
    results = {
        "blocked": False,
        "transformed": False,
        "guard_output_text": None,
        "detectors": {},
        "summary_parts": [],
    }

    # 1. Prompt Injection (block if detected)
    _, pi_valid, pi_score = scanner_pi.scan(text)
    if not pi_valid:
        results["blocked"] = True
        results["detectors"]["malicious_prompt"] = {
            "detected": True,
            "data": {
                "analyzer": "LLMGuard/deberta-v3-prompt-injection-v2",
                "confidence": round(pi_score, 4),
                "action": "blocked",
            },
        }
        results["summary_parts"].append(
            f"Prompt injection detected (confidence: {pi_score:.2f}) and blocked."
        )
        # Stop here — blocked requests don't need further scanning
        return results
    else:
        results["detectors"]["malicious_prompt"] = {"detected": False, "data": None}

    # 2. PII / Anonymize (transform if detected)
    sanitized, anon_valid, anon_score = scanner_anon.scan(text)
    if not anon_valid:
        results["transformed"] = True
        results["guard_output_text"] = sanitized
        # Extract what was found from the vault
        results["detectors"]["confidential_and_pii_entity"] = {
            "detected": True,
            "data": {
                "action": "redacted:replaced",
                "entities": _extract_pii_entities(text, sanitized),
            },
        }
        results["summary_parts"].append("PII detected and redacted.")
    else:
        results["detectors"]["confidential_and_pii_entity"] = {
            "detected": False,
            "data": None,
        }

    # 3. Toxicity (report, don't block — matches AIDR's topic detector behavior)
    _, tox_valid, tox_score = scanner_tox.scan(text)
    if not tox_valid:
        results["detectors"]["topic"] = {
            "detected": True,
            "data": {
                "topic": "toxicity",
                "confidence": round(tox_score, 4),
                "action": "reported",
            },
        }
        results["summary_parts"].append(
            f"Toxic content detected (confidence: {tox_score:.2f})."
        )
    else:
        results["detectors"]["topic"] = {"detected": False, "data": None}

    if not results["summary_parts"]:
        results["summary_parts"].append("No threats detected.")

    return results


def _extract_pii_entities(original: str, sanitized: str) -> list[dict]:
    """Extract detected PII entities by comparing original and sanitized text."""
    import re

    entities = []
    # LLM Guard replaces with [REDACTED_TYPE_N] tokens
    for match in re.finditer(r"\[REDACTED_(\w+?)_(\d+)\]", sanitized):
        entity_type = match.group(1)
        entities.append({
            "type": entity_type,
            "value": match.group(0),  # The redacted token itself
            "action": "redacted:replaced",
        })
    return entities


class AIDRHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if "/v1/guard_chat_completions" not in self.path:
            self.send_error(404)
            return

        content_length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(content_length))

        messages = body.get("guard_input", {}).get("messages", [])
        event_type = body.get("event_type", "input")
        all_text = " ".join(m.get("content", "") for m in messages)

        # Run LLM Guard scanners
        t0 = time.monotonic()
        scan_results = run_scanners(all_text)
        scan_ms = (time.monotonic() - t0) * 1000

        # Build guard_output if transformed
        guard_output = None
        if scan_results["transformed"] and scan_results["guard_output_text"]:
            # Rebuild messages with redacted content
            transformed_messages = []
            for msg in messages:
                content = msg.get("content", "")
                # Re-scan each message individually for accurate per-message redaction
                sanitized, valid, _ = scanner_anon.scan(content)
                transformed_messages.append({
                    "role": msg["role"],
                    "content": sanitized if not valid else content,
                })
            guard_output = {"messages": transformed_messages}

        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        request_id = f"prq_llmguard_{int(time.time() * 1000)}"
        summary = " ".join(scan_results["summary_parts"])

        response = {
            "request_id": request_id,
            "request_time": now,
            "response_time": now,
            "status": "Success",
            "summary": summary,
            "result": {
                "blocked": scan_results["blocked"],
                "transformed": scan_results["transformed"],
                "guard_output": guard_output,
                "detectors": scan_results["detectors"],
                "policy": "llmguard_policy",
                "access_rules": {},
                "fpe_context": None,
            },
        }

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())

        # Console output
        status = (
            "BLOCKED" if scan_results["blocked"]
            else ("TRANSFORMED" if scan_results["transformed"] else "ALLOWED")
        )
        print(f"  [{event_type}] {status} ({scan_ms:.0f}ms): {summary}")

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    print(f"\nAIDR-compatible server running on http://localhost:{PORT}")
    print(f"Endpoint: http://localhost:{PORT}/v1/guard_chat_completions")
    print(f"Powered by: LLM Guard (open-source AI security)")
    print("---")
    server = HTTPServer(("0.0.0.0", PORT), AIDRHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutdown.")
