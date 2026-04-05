"""Session-scoped tool registry (P16).

Assembles the tool pool once at agent init. Immutable after construction.
"""
from app.lib.agent.tool_protocol import Tool


class ToolRegistry:
    """Registry of available tools, frozen after assembly."""

    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' already registered")
        self._tools[tool.name] = tool

    def merge(self, tools: list[Tool]) -> None:
        """Merge external tools (e.g. FMP MCP) into the registry."""
        for tool in tools:
            if tool.name not in self._tools:
                self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    @property
    def names(self) -> set[str]:
        return set(self._tools.keys())

    def to_api_schemas(self) -> list[dict]:
        return [tool.to_api_schema() for tool in self._tools.values()]
