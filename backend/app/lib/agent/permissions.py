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


def _scoped_name(tool_name: str, tool_input: dict[str, Any] | None) -> str | None:
    """Return ``tool:operation`` when *tool_input* carries a non-empty operation."""
    if not isinstance(tool_input, dict):
        return None
    op = tool_input.get("operation")
    if isinstance(op, str) and op.strip():
        return f"{tool_name}:{op.strip()}"
    return None


def resolve(
    tool: Tool,
    tool_input: dict[str, Any],
    *,
    config: dict[str, Any] | None = None,
    classification: ToolClassification | None = None,
) -> Allow | Deny | Ask:
    """Resolve a permission decision for a tool invocation.

    Resolution order:
      1. Config deny list wins over everything (matches ``tool`` or ``tool:operation``).
      2. Config allow list overrides classification — except a bare composite
         name (e.g. ``workspace``) never auto-allows a ``DESTRUCTIVE`` operation
         unless explicitly matched as ``tool:operation``.
      3. ``propose_action`` is always auto-allowed.
      4. READ -> Allow, WRITE/DESTRUCTIVE -> Ask.
    """
    config = config or {}
    perms = config.get("permissions", {})
    deny_patterns: list[str] = perms.get("deny", [])
    allow_patterns: list[str] = perms.get("allow", [])
    scoped = _scoped_name(tool.name, tool_input)

    # 1. Deny list takes priority (supports bare tool name and tool:operation)
    if _matches_any(tool.name, deny_patterns) or (
        scoped is not None and _matches_any(scoped, deny_patterns)
    ):
        return Deny(source="config", message=f"{scoped or tool.name} is denied by config")

    # Resolve effective classification early so bare allow patterns cannot
    # silently auto-allow DESTRUCTIVE operations on composite tools.
    classification = classification or effective_classification(tool, tool_input)

    # 2. Allow list overrides classification
    if scoped is not None and _matches_any(scoped, allow_patterns):
        return Allow(source="config")
    if _matches_any(tool.name, allow_patterns):
        if classification != ToolClassification.DESTRUCTIVE or scoped is None:
            return Allow(source="config")

    # 3. propose_action is always allowed
    if tool.name == "propose_action":
        return Allow(source="propose_action")

    # 4. Effective classification.
    if classification == ToolClassification.READ:
        return Allow(source="classification")

    return Ask(source="classification")
