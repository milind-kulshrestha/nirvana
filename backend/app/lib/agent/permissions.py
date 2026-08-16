"""Typed permission pipeline for the agent harness.

Provides a Decision union (Allow | Deny | Ask) and a resolve() function
that maps a tool invocation to a permission decision based on tool
classification and optional config overrides.
"""

from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch
from typing import Any

from app.lib.agent.tool_protocol import Tool, ToolClassification

# ── Decision types ───────────────────────────────────────────────────

Decision = "Allow | Deny | Ask"


@dataclass(frozen=True)
class Allow:
    """Tool invocation is permitted."""

    source: str

    @property
    def is_allowed(self) -> bool:
        return True


@dataclass(frozen=True)
class Deny:
    """Tool invocation is blocked."""

    source: str
    message: str

    @property
    def is_allowed(self) -> bool:
        return False


@dataclass(frozen=True)
class Ask:
    """Tool invocation requires user confirmation."""

    source: str

    @property
    def is_allowed(self) -> bool:
        return False


# ── Resolver ─────────────────────────────────────────────────────────


def _matches_any(name: str, patterns: list[str]) -> bool:
    """Check if *name* matches any pattern in *patterns* (fnmatch)."""
    return any(fnmatch(name, p) for p in patterns)


def effective_classification(
    tool: Tool, tool_input: dict[str, Any]
) -> ToolClassification:
    classification = getattr(tool, "classification", ToolClassification.WRITE)
    if getattr(tool, "dynamic_classification", None) is not None:
        try:
            classification = tool.dynamic_classification(tool_input)
        except Exception:
            classification = ToolClassification.WRITE
    return classification


def resolve(
    tool: Tool,
    tool_input: dict[str, Any],
    *,
    config: dict[str, Any] | None = None,
    classification: ToolClassification | None = None,
) -> Allow | Deny | Ask:
    """Resolve a permission decision for a tool invocation.

    Resolution order:
      1. Config deny list wins over everything (supports fnmatch wildcards).
      2. Config allow list overrides classification default.
      3. ``propose_action`` is always auto-allowed.
      4. READ -> Allow, WRITE/DESTRUCTIVE -> Ask.
    """
    config = config or {}
    perms = config.get("permissions", {})
    deny_patterns: list[str] = perms.get("deny", [])
    allow_patterns: list[str] = perms.get("allow", [])

    # 1. Deny list takes priority
    if _matches_any(tool.name, deny_patterns):
        return Deny(source="config", message=f"{tool.name} is denied by config")

    # 2. Allow list overrides classification
    if _matches_any(tool.name, allow_patterns):
        return Allow(source="config")

    # 3. propose_action is always allowed
    if tool.name == "propose_action":
        return Allow(source="propose_action")

    # 4. Effective classification. A tool may provide a per-invocation hook
    #    (e.g. execute_python's Tier A/B split by script content); it overrides
    #    the static classification and fails closed to WRITE on any error.
    classification = classification or effective_classification(tool, tool_input)
    if classification == ToolClassification.READ:
        return Allow(source="classification")

    return Ask(source="classification")
