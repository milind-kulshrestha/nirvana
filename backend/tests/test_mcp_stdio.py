"""Phase 3b — stdio MCP transport (issue #101).

StdioMCPConnection maps the official mcp SDK's session results onto the bridge's
MCPConnection dict contract. The SDK session is mocked — no real subprocess is
spawned in tests.
"""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.lib.files.mcp_servers import MCPServer
from app.lib.mcp.stdio import StdioMCPConnection


def _server(slug="fs", command="uvx", args=("mcp-server-filesystem", "/tmp")):
    return MCPServer(
        slug=slug,
        name=slug,
        description="",
        transport="stdio",
        is_builtin=False,
        enabled=True,
        module=None,
        command=command,
        args=list(args),
        env={"TOKEN": "x"},
    )


def _fake_session(*, tools=(), call_result=None):
    """A stand-in ClientSession: initialize/list_tools/call_tool as AsyncMocks."""
    session = SimpleNamespace()
    session.initialize = AsyncMock()
    session.list_tools = AsyncMock(return_value=SimpleNamespace(tools=list(tools)))
    session.call_tool = AsyncMock(return_value=call_result)
    return session


def _patch_sdk(session):
    """Patch stdio_client + ClientSession so no real process spawns.

    stdio_client is an async ctx yielding (read, write); ClientSession is an
    async ctx yielding the session.
    """

    @asynccontextmanager
    async def fake_stdio_client(_params):
        yield ("read", "write")

    @asynccontextmanager
    async def fake_client_session(_read, _write):
        yield session

    return (
        patch("app.lib.mcp.stdio.stdio_client", fake_stdio_client),
        patch("app.lib.mcp.stdio.ClientSession", fake_client_session),
    )


def _tool(name, description="", schema=None):
    return SimpleNamespace(
        name=name, description=description, inputSchema=schema or {"type": "object"}
    )


@pytest.mark.asyncio
async def test_list_tools_maps_sdk_tools_to_spec_dicts():
    session = _fake_session(tools=[_tool("read", "Read a file", {"type": "object"})])
    p1, p2 = _patch_sdk(session)
    with p1, p2:
        specs = await StdioMCPConnection(_server()).list_tools()
    assert specs == [
        {
            "name": "read",
            "description": "Read a file",
            "input_schema": {"type": "object"},
        }
    ]
    session.initialize.assert_awaited_once()


@pytest.mark.asyncio
async def test_call_tool_returns_text_content():
    result = SimpleNamespace(
        content=[
            SimpleNamespace(type="text", text="hello "),
            SimpleNamespace(type="text", text="world"),
        ],
        isError=False,
    )
    session = _fake_session(call_result=result)
    p1, p2 = _patch_sdk(session)
    with p1, p2:
        out = await StdioMCPConnection(_server()).call_tool("read", {"path": "/x"})
    assert out == "hello world"
    session.call_tool.assert_awaited_once_with("read", {"path": "/x"})


@pytest.mark.asyncio
async def test_call_tool_raises_on_error_result():
    result = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="boom")], isError=True
    )
    session = _fake_session(call_result=result)
    p1, p2 = _patch_sdk(session)
    with p1, p2, pytest.raises(RuntimeError, match="boom"):
        await StdioMCPConnection(_server()).call_tool("read", {})


@pytest.mark.asyncio
async def test_bridge_connects_stdio_server_end_to_end():
    """assemble_mcp_tools routes a stdio server through StdioMCPConnection."""
    from app.lib.mcp.bridge import assemble_mcp_tools

    session = _fake_session(
        tools=[_tool("read")],
        call_result=SimpleNamespace(
            content=[SimpleNamespace(type="text", text="file body")], isError=False
        ),
    )
    p1, p2 = _patch_sdk(session)
    with p1, p2:
        tools = await assemble_mcp_tools(servers=[_server(slug="fs")])
        assert {t.name for t in tools} == {"mcp__fs__read"}
        from app.lib.agent.tool_protocol import ToolContext

        res = await tools[0].handler({"path": "/x"}, ToolContext(db=None, user_id=1))
    assert res.output == "file body"
