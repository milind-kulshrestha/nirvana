"""MCP tool bridge (issue #99, epic #89 Phase 3a).

Adapts the tools exposed by enabled MCP servers into harness ``Tool`` objects
so they can be merged into the session tool pool at assembly time
(``harness._assemble_tool_pool``). Two invariants shape the design:

- **Untrusted by default.** External MCP tools carry
  ``ToolClassification.WRITE``, which ``permissions.resolve()`` routes to
  ``Ask`` — the agent must get user confirmation before an MCP tool runs. No
  change to the permission pipeline is needed.
- **A broken server never breaks the turn.** Any per-server connect/list
  failure is logged and skipped; ``assemble_mcp_tools`` always returns cleanly
  so the pool still freezes with the built-ins and any healthy servers.

**In-process transport contract:** a server module (``MCPServer.module``)
exposes the minimal MCP surface — ``async def list_tools() -> list[dict]`` and
``async def call_tool(name, arguments) -> Any``. The stdio transport (spawning
``command``/``args`` via the ``mcp`` SDK) is deferred to Phase 3b.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any, Awaitable, Callable, Protocol

from app.lib.agent.tool_protocol import (
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)
from app.lib.files.mcp_servers import MCPServer, list_servers

logger = logging.getLogger(__name__)

# (tool_name, arguments) -> raw MCP result.
InvokeFn = Callable[[str, dict], Awaitable[Any]]


class MCPConnection(Protocol):
    """A live connection to one MCP server."""

    async def list_tools(self) -> list[dict]: ...

    async def call_tool(self, name: str, arguments: dict) -> Any: ...


ConnectFn = Callable[[MCPServer], Awaitable[MCPConnection]]


def mcp_tool_to_harness(server_slug: str, spec: dict, invoke: InvokeFn) -> Tool:
    """Adapt one MCP tool ``spec`` to a harness ``Tool``.

    The name is namespaced ``mcp__{slug}__{tool}`` so external tools can never
    collide with (or shadow) a built-in. Classification is ``WRITE`` → Ask.
    """
    tool_name = spec["name"]
    namespaced = f"mcp__{server_slug}__{tool_name}"
    input_schema = (
        spec.get("input_schema")
        or spec.get("inputSchema")
        or {"type": "object", "properties": {}}
    )

    async def handler(tool_input: dict, _ctx: ToolContext) -> ToolResult:
        try:
            result = await invoke(tool_name, tool_input)
        except Exception as exc:  # noqa: BLE001 — surface as tool error, not a crash
            return ToolResult(error=f"MCP tool '{namespaced}' failed: {exc}")
        return ToolResult(output=result)

    return Tool(
        name=namespaced,
        description=spec.get("description") or "",
        input_schema=input_schema,
        classification=ToolClassification.WRITE,
        handler=handler,
        display_name=tool_name,
    )


async def _connect_default(server: MCPServer) -> MCPConnection:
    """Default transport: import an in-process server module.

    The module must expose ``list_tools``/``call_tool`` (see module docstring).
    stdio servers are not connected in Phase 3a.
    """
    if server.transport == "in-process":
        if not server.module:
            raise ValueError(f"in-process MCP '{server.slug}' has no module")
        return importlib.import_module(server.module)  # type: ignore[return-value]
    if server.transport == "stdio":
        # Lazy import: only stdio needs the `mcp` SDK, so the in-process path
        # keeps working in environments without it installed (Phase 3b, #101).
        from app.lib.mcp.stdio import StdioMCPConnection

        return StdioMCPConnection(server)
    raise NotImplementedError(f"transport {server.transport!r} not supported")


def _bind_invoke(conn: MCPConnection) -> InvokeFn:
    async def invoke(name: str, arguments: dict) -> Any:
        return await conn.call_tool(name, arguments)

    return invoke


async def assemble_mcp_tools(
    *,
    servers: list[MCPServer] | None = None,
    connect: ConnectFn = _connect_default,
) -> list[Tool]:
    """Adapt every enabled MCP server's tools into harness ``Tool`` objects.

    Failures are isolated per server: a server that raises on connect or
    ``list_tools`` is logged and skipped, never propagated.
    """
    if servers is None:
        servers = list_servers(enabled_only=True)

    tools: list[Tool] = []
    for server in servers:
        if not server.enabled:
            continue
        try:
            conn = await connect(server)
            specs = await conn.list_tools()
        except Exception as exc:  # noqa: BLE001 — one bad server must not break assembly
            logger.warning("MCP server '%s' skipped: %s", server.slug, exc)
            continue

        invoke = _bind_invoke(conn)
        for spec in specs:
            try:
                tools.append(mcp_tool_to_harness(server.slug, spec, invoke))
            except Exception as exc:  # noqa: BLE001 — skip a malformed tool spec
                logger.warning("MCP tool from '%s' skipped: %s", server.slug, exc)
    return tools
