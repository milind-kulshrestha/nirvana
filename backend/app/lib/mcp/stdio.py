"""stdio MCP transport (issue #101, epic #89 Phase 3b).

Connects ``stdio`` MCP servers (``command``/``args``/``env``) via the official
``mcp`` Python SDK and exposes them through the bridge's ``MCPConnection``
protocol (``list_tools``/``call_tool``).

**Lifecycle:** each call runs a self-contained
``stdio_client`` -> ``ClientSession`` -> ``initialize()`` -> op -> teardown
cycle (an ``AsyncExitStack`` closed on exit). No subprocess is held open across
the frozen-pool turn, so there is no harness lifecycle change and no persistent
session pooling in this pass — a deliberate correctness-first tradeoff (each
tool call spawns the server process). Pooling is a future optimization.
"""

from __future__ import annotations

from contextlib import AsyncExitStack
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.lib.files.mcp_servers import MCPServer


class StdioMCPConnection:
    """A per-call MCP connection over stdio to a subprocess-hosted server."""

    def __init__(self, server: MCPServer):
        self._slug = server.slug
        self._params = StdioServerParameters(
            command=server.command or "",
            args=list(server.args),
            env=dict(server.env) or None,
        )

    async def _enter_session(self, stack: AsyncExitStack) -> ClientSession:
        read, write = await stack.enter_async_context(stdio_client(self._params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return session

    async def list_tools(self) -> list[dict]:
        async with AsyncExitStack() as stack:
            session = await self._enter_session(stack)
            result = await session.list_tools()
            return [
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.inputSchema,
                }
                for tool in result.tools
            ]

    async def call_tool(self, name: str, arguments: dict) -> Any:
        async with AsyncExitStack() as stack:
            session = await self._enter_session(stack)
            result = await session.call_tool(name, arguments)
            text = _content_text(result)
            if getattr(result, "isError", False):
                raise RuntimeError(text or f"MCP tool '{name}' returned an error")
            return text


def _content_text(result: Any) -> str:
    """Concatenate the text blocks of a CallToolResult into a string."""
    parts = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
    return "".join(parts)
