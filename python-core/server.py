"""Nirvana Python backend sidecar entry point.

Launched by the Tauri shell plugin. Starts the FastAPI server on port 6900
in single-user (desktop) mode and prints the NIRVANA_BACKEND_READY sentinel
so the Rust host knows the backend is accepting connections.
"""

import os
import sys

# Ensure the backend package is importable.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(ROOT, "backend")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

# Desktop mode defaults.
os.environ.setdefault("SINGLE_USER_MODE", "true")

import uvicorn  # noqa: E402


class _ReadyFilter:
    """Uvicorn log filter that emits the ready sentinel once."""

    _sent = False

    def filter(self, record):
        if not self._sent and "Started server process" in record.getMessage():
            self._sent = True
            # Flush so the Rust host sees the line immediately.
            print("NIRVANA_BACKEND_READY", flush=True)
        return True


if __name__ == "__main__":
    import logging

    logging.getLogger("uvicorn").addFilter(_ReadyFilter())

    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=6900,
        log_level="info",
    )
