"""Phase 3a — MCP tool bridge (issue #99).

Adapt enabled MCP servers' tools into the harness tool pool: namespaced,
Ask-classified, and resilient to a broken server never breaking the turn.
"""

import pytest

from app.lib.agent import permissions
from app.lib.agent.tool_protocol import ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.files.mcp_servers import MCPServer
from app.lib.mcp.bridge import assemble_mcp_tools, mcp_tool_to_harness


def _server(slug="demo", *, enabled=True, transport="in-process", module="mod"):
    return MCPServer(
        slug=slug,
        name=slug,
        description="",
        transport=transport,
        is_builtin=False,
        enabled=enabled,
        module=module,
        command=None,
    )


class FakeConn:
    """Minimal in-process MCP connection: async list_tools/call_tool."""

    def __init__(self, specs, results=None, *, fail_list=False):
        self._specs = specs
        self._results = results or {}
        self._fail_list = fail_list
        self.calls = []

    async def list_tools(self):
        if self._fail_list:
            raise RuntimeError("list boom")
        return self._specs

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return self._results.get(name, "ok")


def _ctx():
    return ToolContext(db=None, user_id=1)


def test_adapts_spec_to_namespaced_ask_tool():
    async def invoke(name, args):
        return "ok"

    tool = mcp_tool_to_harness(
        "demo",
        {"name": "search", "description": "d", "input_schema": {"type": "object"}},
        invoke,
    )
    assert tool.name == "mcp__demo__search"
    assert tool.classification == ToolClassification.WRITE
    # External MCP tool → Ask through the existing permission pipeline.
    decision = permissions.resolve(tool, {})
    assert type(decision).__name__ == "Ask"


@pytest.mark.asyncio
async def test_handler_invokes_connection_and_wraps_result():
    async def invoke(name, args):
        return {"echo": args}

    tool = mcp_tool_to_harness("demo", {"name": "echo"}, invoke)
    res = await tool.handler({"q": 1}, _ctx())
    assert res.error is None
    assert res.output == {"echo": {"q": 1}}


@pytest.mark.asyncio
async def test_handler_returns_error_on_invoke_failure():
    async def invoke(name, args):
        raise RuntimeError("nope")

    tool = mcp_tool_to_harness("demo", {"name": "x"}, invoke)
    res = await tool.handler({}, _ctx())
    assert res.is_error


@pytest.mark.asyncio
async def test_assemble_merges_enabled_inprocess_tools_namespaced():
    conn = FakeConn([{"name": "read", "description": ""}, {"name": "write"}])

    async def connect(server):
        return conn

    tools = await assemble_mcp_tools(servers=[_server(slug="fs")], connect=connect)
    assert {t.name for t in tools} == {"mcp__fs__read", "mcp__fs__write"}

    reg = ToolRegistry()
    reg.merge(tools)
    assert "mcp__fs__read" in reg.names


@pytest.mark.asyncio
async def test_disabled_server_contributes_nothing():
    conn = FakeConn([{"name": "read"}])

    async def connect(server):
        return conn

    tools = await assemble_mcp_tools(
        servers=[_server(slug="off", enabled=False)], connect=connect
    )
    assert tools == []


@pytest.mark.asyncio
async def test_failing_server_skipped_without_raising():
    good = FakeConn([{"name": "ok"}])

    async def connect(server):
        if server.slug == "bad":
            raise RuntimeError("connect fail")
        return good

    tools = await assemble_mcp_tools(
        servers=[_server(slug="good"), _server(slug="bad")], connect=connect
    )
    assert {t.name for t in tools} == {"mcp__good__ok"}


@pytest.mark.asyncio
async def test_server_whose_list_raises_is_skipped():
    conn = FakeConn([], fail_list=True)

    async def connect(server):
        return conn

    tools = await assemble_mcp_tools(servers=[_server(slug="x")], connect=connect)
    assert tools == []


@pytest.mark.asyncio
async def test_adapted_tool_call_reaches_connection():
    conn = FakeConn([{"name": "read"}], results={"read": "file contents"})

    async def connect(server):
        return conn

    tools = await assemble_mcp_tools(servers=[_server(slug="fs")], connect=connect)
    res = await tools[0].handler({"path": "/x"}, _ctx())
    assert res.output == "file contents"
    assert conn.calls == [("read", {"path": "/x"})]
