"""CLI entry point: aidr-instrument <command> [args...]

Launches the user's command with AIDR auto-instrumentation enabled.
Follows the same pattern as ddtrace-run: sets environment variables
and prepends a bootstrap directory to PYTHONPATH so sitecustomize.py
runs before the user's application.

Usage:
    aidr-instrument python my_app.py
    aidr-instrument python -m my_module
    aidr-instrument gunicorn app:app
"""

from __future__ import annotations

import os
import sys
import subprocess


def main() -> None:
    if len(sys.argv) < 2:
        print(
            "Usage: aidr-instrument <command> [args...]\n"
            "\n"
            "Examples:\n"
            "  aidr-instrument python my_app.py\n"
            "  aidr-instrument python -m uvicorn main:app\n"
            "\n"
            "Environment variables:\n"
            "  CS_AIDR_BASE_URL   AIDR API base URL\n"
            "  CS_AIDR_TOKEN      AIDR collector API token\n"
            "  CS_AIDR_MODE       enforce | monitor | dry-run (default: enforce)\n"
            "  CS_AIDR_APP_ID     Application identifier\n"
            "  CS_AIDR_APP_NAME   Application display name\n"
            "  CS_AIDR_LOG_LEVEL  debug | info | warning | error (default: info)\n"
        )
        sys.exit(1)

    env = os.environ.copy()

    # Signal to sitecustomize.py that it should activate
    env["AIDR_AUTOINSTRUMENT_ENABLED"] = "1"

    # Prepend the _bootstrap directory to PYTHONPATH so our
    # sitecustomize.py runs before the user's application
    bootstrap_dir = os.path.dirname(os.path.abspath(__file__))
    existing_path = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        bootstrap_dir + os.pathsep + existing_path if existing_path else bootstrap_dir
    )

    # Execute the user's command
    result = subprocess.run(sys.argv[1:], env=env)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
