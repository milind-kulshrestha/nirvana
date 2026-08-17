"""Typed tool protocol for the agent harness (P1).

Every tool is a Tool dataclass with behavioral metadata, a typed handler,
and a structured ToolResult return type.
"""

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Awaitable, Callable


class ToolClassification(Enum):
    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"


class MutationTrigger(str, Enum):
    USER_TURN = "user_turn"
    WORKFLOW_RUN = "workflow_run"
    APPROVED_SCHEDULE = "approved_schedule"


@dataclass
class ToolContext:
    """Runtime context passed to every tool handler."""

    db: Any  # SQLAlchemy Session
    user_id: int
    conversation_id: int | None = None
    skill_manager: Any = None
    trigger: MutationTrigger | None = None


@dataclass
class ToolResult:
    """Structured result from a tool execution."""

    output: Any = None
    error: str | None = None
    state_patch: Any = None

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def __str__(self) -> str:
        if self.error:
            return f"Error: {self.error}"
        if isinstance(self.output, str):
            return self.output
        return json.dumps(self.output, indent=2, default=str)


ToolHandler = Callable[[dict, ToolContext], Awaitable[ToolResult]]


@dataclass
class Tool:
    """A single agent tool with behavioral metadata (P1)."""

    name: str
    description: str
    input_schema: dict
    classification: ToolClassification
    handler: ToolHandler
    max_result_tokens: int = 4000
    display_name: str | None = None
    # str for a simple tool; dict[op, str] for a composite domain tool whose
    # activity text varies per operation (resolve via
    # builtin_tools.resolve_activity_text).
    activity_template: "str | dict[str, str | None] | None" = None
    render_hint: str | None = None  # "table" | "chart" | "quote_card" | "metric" | None
    # Optional per-invocation classification hook. When set, the permission
    # pipeline calls it with the tool_input to derive an *effective*
    # classification, overriding the static `classification` above. Used by
    # execute_python, whose Tier A (READ→auto-run) vs Tier B (WRITE→Ask) split
    # depends on the script content, not the tool identity (GH #90).
    dynamic_classification: Callable[[dict], "ToolClassification"] | None = None
    # Optional per-invocation render-hint hook. When set, the harness calls it
    # with the tool_input to derive the *effective* render_hint, overriding the
    # static `render_hint` above. Used by composite domain tools whose ops render
    # differently (quote_card vs chart vs table) under one tool identity (#220).
    dynamic_render_hint: Callable[[dict], "str | None"] | None = None
    # View resource(s) this tool mutates, e.g. ("watchlists",). The confirm-
    # resume path emits these in the action_executed event so the frontend
    # refreshes exactly the right view — no name-based heuristic (GH #22).
    affects_resources: tuple[str, ...] = ()

    def __post_init__(self):
        if self.display_name is None:
            self.display_name = self.name

    @property
    def is_read_only(self) -> bool:
        return self.classification == ToolClassification.READ

    @property
    def is_destructive(self) -> bool:
        return self.classification == ToolClassification.DESTRUCTIVE

    def to_api_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }
