"""Progressive tool disclosure bridge for large MCP tool catalogs (#134).

Invariants:
- **Core tools never defer.** Only external MCP tools (``mcp__*``) are
  eligible for deferral.
- **Threshold gate on every assembly:** if deferrable MCP schemas consume less
  than ``threshold_ratio`` (default 10%) of the model's context window, this is
  a strict no-op and all schemas pass through directly.
- **Stateless per assembly:** rebuilt directly from the live ``ToolRegistry``
  before freeze so the catalog can never drift from registered tools.
- **Zero permission bypass:** ``tool_call`` derives its classification
  dynamically from the underlying deferred tool (``WRITE`` -> Ask for MCP tools)
  and dispatches through ``execute_tool`` so hooks/validation still fire.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.lib.agent.tool_executor import execute_tool
from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolContext, ToolResult
from app.lib.agent.tool_registry import ToolRegistry

BRIDGE_TOOL_NAMES = frozenset({"tool_search", "tool_describe", "tool_call"})
_MCP_PREFIX = "mcp__"
_DEFAULT_THRESHOLD_RATIO = 0.10


def _estimate_schema_tokens(schemas: list[dict[str, Any]]) -> int:
    if not schemas:
        return 0
    return max(1, len(json.dumps(schemas, default=str)) // 4)


def _is_deferrable(tool_name: str) -> bool:
    return tool_name.startswith(_MCP_PREFIX)


def apply_progressive_disclosure(
    registry: ToolRegistry,
    *,
    context_window: int,
    threshold_ratio: float = _DEFAULT_THRESHOLD_RATIO,
) -> list[dict[str, Any]]:
    """Return the LLM-visible API schemas, deferring MCP tools if over budget.

    Must be called before ``registry.freeze()`` so bridge tools can be
    registered into the live pool when deferral activates.
    """
    all_tools = [
        t for name in sorted(registry.names) if (t := registry.get(name)) is not None
    ]
    deferred: dict[str, Tool] = {
        t.name: t for t in all_tools if _is_deferrable(t.name)
    }
    if not deferred:
        return registry.to_api_schemas()

    deferred_schemas = [t.to_api_schema() for t in deferred.values()]
    budget_tokens = max(1, int(context_window * threshold_ratio))
    if _estimate_schema_tokens(deferred_schemas) < budget_tokens:
        return registry.to_api_schemas()

    async def handle_tool_search(inp: dict[str, Any], _ctx: ToolContext) -> ToolResult:
        query = str(inp.get("query") or "").strip().lower()
        limit = max(1, min(int(inp.get("limit") or 10), 30))
        tokens = [tok for tok in re.split(r"[\s_\-]+", query) if tok]
        scored: list[tuple[int, Tool]] = []
        for tool in deferred.values():
            hay = f"{tool.name} {tool.description}".lower()
            if not tokens:
                score = 1
            else:
                score = sum(1 for tok in tokens if tok in hay)
            if score > 0:
                scored.append((score, tool))
        scored.sort(key=lambda pair: (-pair[0], pair[1].name))
        matches = [
            {
                "name": t.name,
                "description": (t.description or "")[:200],
            }
            for _, t in scored[:limit]
        ]
        return ToolResult(
            output={"total_deferred": len(deferred), "matches": matches}
        )

    async def handle_tool_describe(inp: dict[str, Any], _ctx: ToolContext) -> ToolResult:
        name = str(inp.get("name") or "").strip()
        target = deferred.get(name)
        if target is None:
            return ToolResult(error=f"Deferred tool '{name}' not found.")
        return ToolResult(
            output={
                "name": target.name,
                "description": target.description,
                "input_schema": target.input_schema,
                "classification": target.classification.value,
            }
        )

    def classify_tool_call(inp: dict[str, Any]) -> ToolClassification:
        name = str((inp or {}).get("name") or "").strip()
        target = deferred.get(name)
        if target is None:
            return ToolClassification.WRITE
        if target.dynamic_classification is not None:
            return target.dynamic_classification(dict(inp.get("arguments") or {}))
        return target.classification

    async def handle_tool_call(inp: dict[str, Any], ctx: ToolContext) -> ToolResult:
        name = str(inp.get("name") or "").strip()
        target = deferred.get(name)
        if target is None:
            return ToolResult(
                error=f"Deferred tool '{name}' not found. Use tool_search first."
            )
        arguments = inp.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return ToolResult(error="tool_call 'arguments' must be a JSON object.")
        return await execute_tool(target, arguments, ctx)

    bridge_tools = [
        Tool(
            name="tool_search",
            description=(
                f"Search {len(deferred)} deferred external MCP tools by keyword "
                "before describing or calling them."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search keywords."},
                    "limit": {"type": "integer", "description": "Max matches (default 10)."},
                },
                "required": ["query"],
            },
            classification=ToolClassification.READ,
            handler=handle_tool_search,
            display_name="Search Tools",
            activity_template="Searching deferred tools for {query}",
        ),
        Tool(
            name="tool_describe",
            description="Inspect the full parameter schema of one deferred MCP tool.",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Exact MCP tool name."},
                },
                "required": ["name"],
            },
            classification=ToolClassification.READ,
            handler=handle_tool_describe,
            display_name="Describe Tool",
            activity_template="Inspecting schema for {name}",
        ),
        Tool(
            name="tool_call",
            description=(
                "Invoke a deferred MCP tool by exact name and JSON arguments "
                "(routes through normal permissions)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Exact MCP tool name."},
                    "arguments": {
                        "type": "object",
                        "description": "Arguments matching the tool's input_schema.",
                    },
                },
                "required": ["name"],
            },
            classification=ToolClassification.WRITE,
            dynamic_classification=classify_tool_call,
            handler=handle_tool_call,
            display_name="Call Deferred Tool",
            activity_template="Calling deferred tool {name}",
        ),
    ]

    for bt in bridge_tools:
        if registry.get(bt.name) is None:
            registry.register(bt)

    return [
        t.to_api_schema()
        for name in sorted(registry.names)
        if not _is_deferrable(name) and (t := registry.get(name)) is not None
    ]
