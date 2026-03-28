# AIDR Auto-Instrumentation Agent

**Zero-code-change security instrumentation for AI SDK calls.**

An OpenTelemetry-based auto-instrumentation agent that intercepts OpenAI and Anthropic Python SDK calls, routing them through CrowdStrike AIDR for real-time threat detection, policy enforcement, and sensitive data protection — without modifying application code.

## The Problem

AIDR's current Application collector requires developers to manually wrap every AI call:

```python
# Developer must add this boilerplate to every AI call
from crowdstrike_aidr import AIGuard
guard = AIGuard(base_url_template=..., token=...)
result = guard.guard_chat_completions(guard_input={"messages": msgs}, ...)
if result.blocked:
    # handle block
# then make the actual AI call
```

This creates friction, coverage gaps, and depends on developer discipline.

AIDR's existing OTel collector receives telemetry but **cannot enforce** — it's one-way, passive monitoring only.

## The Solution

This agent bridges the gap: **OTel-style auto-instrumentation with AIDR enforcement power.**

```python
# Developer's code is UNCHANGED
from openai import OpenAI
client = OpenAI()
response = client.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": "..."}]
)
# AIDR automatically guards input and output behind the scenes
```

## Architecture

```
Developer code (unchanged)
  client.chat.completions.create(model="gpt-4o", messages=[...])
        │
        ▼
┌──────────────────────────────────────────────────┐
│  OTel BaseInstrumentor (wrapt wrapper)           │
│                                                  │
│  1. Extract messages, model from kwargs          │
│  2. AIDR input guard (crowdstrike-aidr SDK)      │
│     • blocked → raise AIDRBlockedError           │
│     • transformed → swap messages in kwargs      │
│  3. Start OTel span (gen_ai.chat)                │
│     • gen_ai.request.model                       │
│     • gen_ai.system (provider)                   │
│     • gen_ai.input.messages                      │
│  4. Call original SDK ──▶ OpenAI / Anthropic     │
│  5. AIDR output guard                            │
│     • blocked → raise AIDRBlockedError           │
│     • transformed → mutate response content      │
│  6. Record gen_ai.output.messages in span        │
│  7. Return response to application               │
└──────────────────────────────────────────────────┘
        │                           │
        ▼                           ▼
  OTel SpanExporter            AIDR LogScale
  (any backend)              (via guard API logs)
```

## Quick Start

### Install

```bash
pip install -e ".[all]"
```

### Activate (3 ways)

**1. CLI wrapper (recommended — like ddtrace-run):**
```bash
export CS_AIDR_BASE_URL="https://api.crowdstrike.com/aidr/aiguard"
export CS_AIDR_TOKEN="pts_your_token_here"

aidr-instrument python my_app.py
```

**2. OTel auto-discovery:**
```bash
opentelemetry-instrument python my_app.py
```

**3. Explicit import:**
```python
import aidr_autoinstrument
aidr_autoinstrument.activate()
```

### Dry-Run Mode (no AIDR credentials needed)

```bash
CS_AIDR_MODE=dry-run aidr-instrument python my_app.py
```

## Configuration

All via environment variables:

| Variable | Description | Default |
|----------|-------------|---------|
| `CS_AIDR_BASE_URL` | AIDR API endpoint | (required) |
| `CS_AIDR_TOKEN` | Collector API token (`pts_...`) | (required) |
| `CS_AIDR_MODE` | `enforce` / `monitor` / `dry-run` | `enforce` |
| `CS_AIDR_APP_ID` | Application identifier in AIDR logs | `aidr-autoinstrument` |
| `CS_AIDR_APP_NAME` | Application display name | `AIDR Auto-Instrument Agent` |
| `CS_AIDR_USER_ID` | User identifier | `$USER` |
| `CS_AIDR_LOG_LEVEL` | `debug` / `info` / `warning` / `error` | `info` |
| `CS_AIDR_TIMEOUT` | Guard API timeout (seconds) | `10` |

## Modes

| Mode | AIDR Calls | Blocking | Transformation | Use Case |
|------|-----------|----------|---------------|----------|
| **enforce** | Yes | Yes | Yes | Production enforcement |
| **monitor** | Yes | No | No | Baseline collection, policy tuning |
| **dry-run** | No | No | No | Verify instrumentation works |

## Supported SDKs

| SDK | Methods Instrumented | Input Guard | Output Guard |
|-----|---------------------|-------------|-------------|
| OpenAI (`openai`) | `chat.completions.create` (sync + async) | Yes | Yes (non-streaming) |
| Anthropic (`anthropic`) | `messages.create` (sync + async) | Yes | Yes (non-streaming) |

### Anthropic Message Normalization

AIDR expects OpenAI Chat Completions format. The agent automatically handles Anthropic's differences:

- **System prompt**: Anthropic's separate `system` kwarg → prepended as `{"role": "system", ...}` message
- **Content blocks**: `[{"type": "text", "text": "..."}]` → flattened to plain string
- **Response format**: `message.content[0].text` → extracted and guarded

Transformed messages are converted back to Anthropic format before the SDK call.

## Design Decisions

### Built on the official crowdstrike-aidr SDK
The guard client wraps `AIGuard` from `crowdstrike-aidr` rather than making raw HTTP calls. Gets retries, auth handling, and response parsing for free.

### OTel BaseInstrumentor pattern
Inherits from OpenTelemetry's `BaseInstrumentor`, uses `wrapt.wrap_function_wrapper()` — the same patterns used by every standard OTel instrumentor. Registers via `pyproject.toml` entry points for `opentelemetry-instrument` auto-discovery.

### Fail-open
Every AIDR guard call is wrapped in try/except. On timeout, network error, or auth failure, the original AI call proceeds unimpeded. The security layer never breaks the application.

### gen_ai.* semantic conventions
OTel spans include standardized GenAI attributes (`gen_ai.system`, `gen_ai.request.model`, `gen_ai.input.messages`, etc.) — the same conventions AIDR's OTel collector already maps.

## POC Limitations

- **Streaming**: Only input is guarded for streaming responses. Output guard requires buffering chunks — deferred to production implementation.
- **Async AIDR calls**: The guard uses sync httpx in async wrappers. Production would use an async client to avoid brief event loop blocking.
- **SDK coverage**: Only OpenAI and Anthropic. Production would add boto3 (Bedrock), google-generativeai (Gemini), Cohere, etc.

## File Structure

```
src/aidr_autoinstrument/
├── __init__.py              # activate() / deactivate() / is_active()
├── _config.py               # AIDRConfig from environment variables
├── _exceptions.py           # AIDRBlockedError
├── _guard.py                # Fail-open wrapper around crowdstrike-aidr AIGuard
├── _normalizer.py           # Anthropic ↔ OpenAI message format conversion
├── _instrumentor.py         # OTel BaseInstrumentor subclass (orchestrator)
├── _openai_wrapper.py       # OpenAI wrapt wrapper (input → call → output)
├── _anthropic_wrapper.py    # Anthropic wrapt wrapper (with normalization)
├── _span_helper.py          # OTel span creation with gen_ai.* attributes
└── _bootstrap/
    ├── cli.py               # aidr-instrument CLI entry point
    └── sitecustomize.py     # Auto-activation for CLI mode
```
