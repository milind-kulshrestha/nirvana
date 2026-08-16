"""Diagnostics routes — resolved dependency versions, no configuration.

Issue #238: a debug diagnostic that reports the resolved LiteLLM version without
exposing configuration secrets. The payload is built entirely from installed-
package metadata (see ``app.lib.diagnostics``); it never reads
``config_manager`` / ``Settings`` / API keys, so by construction it cannot leak
secrets.
"""

from fastapi import APIRouter

from app.lib.diagnostics import dependency_version_diagnostics

router = APIRouter()


@router.get("/versions")
async def get_dependency_versions():
    """Resolved dependency versions for debugging.

    Returns ``{"litellm": {"pinned", "resolved", "matches_pin"}}`` — version
    strings only. No configuration keys or secret values are included.
    """
    return dependency_version_diagnostics()
