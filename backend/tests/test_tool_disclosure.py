"""Tests for progressive tool disclosure bridge for MCP tools (#134)."""

import asyncio

from app.lib.agent.tool_disclosure import (
    BRIDGE_TOOL_NAMES,
    apply_progressive_disclosure,
)
from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolContext, ToolResult
from app.lib.agent.tool_registry import ToolRegistry


def _make_tool(name: str, desc: str, cls: ToolClassification = ToolClassification.WRITE) -> Tool:
    async def handler(inp, ctx):
        return ToolResult(output={"tool": name, "received": inp})

    return Tool(
        name=name,
        description=desc,
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "x" * 200},
                "limit": {"type": "integer", "description": "y" * 200},
            },
        },
        classification=cls,
        handler=handler,
    )


class TestProgressiveToolDisclosure:
    def test_noop_below_threshold_keeps_all_tools_direct(self):
        reg = ToolRegistry()
        reg.register(_make_tool("stocks", "Core stock data", ToolClassification.READ))
        reg.register(_make_tool("mcp__demo__ping", "Ping demo server"))

        schemas = apply_progressive_disclosure(
            reg, context_window=200_000, threshold_ratio=0.10
        )
        names = {s["name"] for s in schemas}
        assert "stocks" in names
        assert "mcp__demo__ping" in names
        assert not (names & BRIDGE_TOOL_NAMES)

    def test_defers_only_mcp_tools_when_above_threshold_and_bridges_them(self):
        reg = ToolRegistry()
        reg.register(_make_tool("stocks", "Core stock data", ToolClassification.READ))
        for i in range(15):
            reg.register(
                _make_tool(
                    f"mcp__broker__op_{i}",
                    f"Broker operation {i} for options chain and Greeks analytics",
                    ToolClassification.WRITE,
                )
            )

        # Tiny context window forces MCP schemas over the 10% threshold
        schemas = apply_progressive_disclosure(
            reg, context_window=2_000, threshold_ratio=0.10
        )
        names = {s["name"] for s in schemas}
        # Core tools never defer
        assert "stocks" in names
        # MCP tools are omitted from direct schema payload
        assert not any(n.startswith("mcp__") for n in names)
        # Bridge tools are present in both schema payload and registry
        assert BRIDGE_TOOL_NAMES.issubset(names)

        ctx = ToolContext(db=None, user_id=1, conversation_id=1)

        # tool_search finds deferred MCP tools
        search_tool = reg.get("tool_search")
        r_search = asyncio.run(search_tool.handler({"query": "options op_3"}, ctx))
        assert r_search.is_error is False
        found_names = [m["name"] for m in r_search.output["matches"]]
        assert "mcp__broker__op_3" in found_names

        # tool_describe returns full input_schema
        desc_tool = reg.get("tool_describe")
        r_desc = asyncio.run(
            desc_tool.handler({"name": "mcp__broker__op_3"}, ctx)
        )
        assert r_desc.is_error is False
        assert r_desc.output["name"] == "mcp__broker__op_3"
        assert "properties" in r_desc.output["input_schema"]

        # tool_call inherits the underlying tool's WRITE classification and dispatches
        call_tool = reg.get("tool_call")
        assert call_tool.dynamic_classification is not None
        assert (
            call_tool.dynamic_classification({"name": "mcp__broker__op_3"})
            == ToolClassification.WRITE
        )
        r_call = asyncio.run(
            call_tool.handler(
                {"name": "mcp__broker__op_3", "arguments": {"query": "AAPL"}}, ctx
            )
        )
        assert r_call.is_error is False
        assert r_call.output == {
            "tool": "mcp__broker__op_3",
            "received": {"query": "AAPL"},
        }

    def test_tool_call_rejects_unknown_or_non_deferred_tools(self):
        reg = ToolRegistry()
        reg.register(_make_tool("stocks", "Core", ToolClassification.READ))
        for i in range(10):
            reg.register(_make_tool(f"mcp__s__t_{i}", f"Tool {i}"))

        apply_progressive_disclosure(reg, context_window=1_000, threshold_ratio=0.10)
        ctx = ToolContext(db=None, user_id=1, conversation_id=1)
        call_tool = reg.get("tool_call")

        r_missing = asyncio.run(
            call_tool.handler({"name": "mcp__s__nope", "arguments": {}}, ctx)
        )
        assert r_missing.is_error is True
