"""_assemble_tool_pool merges MCP tools before freezing (issue #99, Phase 3a).

The MCP merge must land in the pool before the IP5/P16 freeze, and a failure
in the MCP subsystem must never break turn assembly — the pool still freezes
with the built-ins.
"""

from unittest.mock import AsyncMock, patch

import pytest

from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult
from app.lib.agent.tool_registry import ToolRegistry


def _build_agent():
    from app.lib.agent.harness import InvestmentAgent

    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.registry = ToolRegistry()
    return agent


async def _handler(_input, _ctx):
    return ToolResult(output="x")


def _tool(name, classification=ToolClassification.WRITE):
    return Tool(
        name=name,
        description="",
        input_schema={},
        classification=classification,
        handler=_handler,
    )


@pytest.mark.asyncio
async def test_assemble_tool_pool_merges_mcp_tools_before_freeze():
    agent = _build_agent()
    with patch(
        "app.lib.agent.harness.assemble_mcp_tools",
        new=AsyncMock(return_value=[_tool("mcp__fs__read")]),
    ):
        await agent._assemble_tool_pool()
    assert "mcp__fs__read" in agent.registry.names
    assert agent.registry.is_frozen


@pytest.mark.asyncio
async def test_assemble_tool_pool_survives_mcp_failure():
    agent = _build_agent()
    agent.registry.register(_tool("builtin_x", ToolClassification.READ))
    with patch(
        "app.lib.agent.harness.assemble_mcp_tools",
        new=AsyncMock(side_effect=RuntimeError("mcp down")),
    ):
        await agent._assemble_tool_pool()
    assert agent.registry.is_frozen
    assert "builtin_x" in agent.registry.names
