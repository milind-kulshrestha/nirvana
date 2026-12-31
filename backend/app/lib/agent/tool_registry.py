"""Session-scoped tool registry (IP5 / P16).

Assembles the tool pool once at agent init. After `freeze()` the registry
rejects mutations — this enforces the P16 invariant that no tool can
appear mid-session that wasn't in the initial assembly.
"""
from app.lib.agent.tool_protocol import Tool


class RegistryFrozenError(RuntimeError):
    """Raised when attempting to mutate a frozen ToolRegistry."""


class ToolRegistry:
    """Registry of available tools. Mutable during assembly, frozen for the session."""

    def __init__(self):
        self._tools: dict[str, Tool] = {}
        self._frozen: bool = False

    def register(self, tool: Tool) -> None:
        self._guard_mutation()
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' already registered")
        self._tools[tool.name] = tool

    def merge(self, tools: list[Tool]) -> None:
        """Merge external tools (e.g. MCP servers) into the registry."""
        self._guard_mutation()
        for tool in tools:
            if tool.name not in self._tools:
                self._tools[tool.name] = tool

    def unregister(self, name: str) -> bool:
        """Remove a tool before freeze (used to prune inactive skill/MCP tools)."""
        self._guard_mutation()
        return self._tools.pop(name, None) is not None

    def freeze(self) -> None:
        """Finalize the pool; subsequent mutations raise RegistryFrozenError."""
        self._frozen = True

    @property
    def is_frozen(self) -> bool:
        return self._frozen

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    @property
    def names(self) -> set[str]:
        return set(self._tools.keys())

    def to_api_schemas(self) -> list[dict]:
        return [tool.to_api_schema() for tool in self._tools.values()]

    def _guard_mutation(self) -> None:
        if self._frozen:
            raise RegistryFrozenError(
                "ToolRegistry is frozen — tool pool is session-scoped and immutable after assembly"
            )
