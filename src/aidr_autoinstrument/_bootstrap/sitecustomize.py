"""Auto-activate AIDR instrumentation when loaded via sitecustomize.

This file is placed on PYTHONPATH by the `aidr-instrument` CLI wrapper.
It runs before the user's application starts, enabling zero-code-change
instrumentation.

Only activates when AIDR_AUTOINSTRUMENT_ENABLED=1 is set in the
environment (to avoid accidental activation).
"""

import os

if os.environ.get("AIDR_AUTOINSTRUMENT_ENABLED") == "1":
    import aidr_autoinstrument

    aidr_autoinstrument.activate()
