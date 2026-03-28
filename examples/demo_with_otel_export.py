"""Example: AIDR auto-instrumentation with OTel console export.

Demonstrates the dual value proposition: AIDR security enforcement
AND OpenTelemetry observability from a single instrumentation agent.

Spans are exported to console showing gen_ai.* semantic convention
attributes alongside AIDR guard decisions.

Requirements:
  pip install opentelemetry-sdk opentelemetry-exporter-otlp
"""

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
)

# --- Set up OTel with console export ---
provider = TracerProvider()
provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
trace.set_tracer_provider(provider)

# --- Activate AIDR auto-instrumentation ---
import aidr_autoinstrument  # noqa: E402

aidr_autoinstrument.activate()

# --- Normal application code (unchanged) ---
from openai import OpenAI  # noqa: E402

client = OpenAI()

print("\n=== Sending request through AIDR + OTel ===\n")

response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Explain quantum computing in one sentence."},
    ],
)

print(f"\nResponse: {response.choices[0].message.content}")
print("\n=== Check console output above for OTel span with gen_ai.* attributes ===")

# Flush spans
provider.shutdown()
