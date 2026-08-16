"""Resolved-dependency diagnostics.

Surfaces the *resolved* version of pinned dependencies for startup logging and
a debug endpoint, without reading any configuration. The goal (issue #238) is
that a single reviewed LiteLLM version is resolved everywhere — local dev, CI,
Docker, and the Tauri sidecar all install from ``backend/requirements.txt`` —
and that the resolved version is observable at runtime.

This module never imports or reads ``config_manager`` / ``Settings`` and never
touches API keys, so the diagnostics it produces cannot leak configuration
secrets. It reports only dependency version strings read from package metadata.
"""

from __future__ import annotations

import importlib.metadata as _metadata
from typing import Optional

# The reviewed, exact-pinned LiteLLM version. This is the single source of truth
# for the pin and must stay in lockstep with the ``litellm==`` line in
# ``backend/requirements.txt`` (a test guards the drift). Bumping this is an
# explicit dependency-upgrade PR that must keep the compatibility suite in
# ``tests/test_harness_litellm.py`` green — see
# ``docs/contributing/dependencies.md``.
PINNED_LITELLM_VERSION = "1.89.0"


def resolved_litellm_version() -> Optional[str]:
    """The LiteLLM version actually installed in this environment.

    Reads installed-package metadata (``importlib.metadata``); returns ``None``
    if LiteLLM is not importable so callers can log the mismatch rather than
    crash startup.
    """
    try:
        return _metadata.version("litellm")
    except _metadata.PackageNotFoundError:  # pragma: no cover — defensive
        return None


def litellm_version_diagnostics() -> dict:
    """Resolved-version diagnostic for LiteLLM — version strings only, no config.

    Shape: ``{"pinned": str, "resolved": str | None, "matches_pin": bool}``.
    Contains no configuration keys and no secret values by construction.
    """
    resolved = resolved_litellm_version()
    return {
        "pinned": PINNED_LITELLM_VERSION,
        "resolved": resolved,
        "matches_pin": resolved == PINNED_LITELLM_VERSION,
    }


def dependency_version_diagnostics() -> dict:
    """Aggregate resolved-version diagnostics for the debug endpoint.

    Only dependency version metadata is reported — never configuration — so the
    payload is safe to expose. New pinned dependencies are added as named blocks
    here, each carrying ``pinned`` / ``resolved`` / ``matches_pin``.
    """
    return {
        "litellm": litellm_version_diagnostics(),
    }
