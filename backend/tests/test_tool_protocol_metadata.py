"""Tests for Tool protocol metadata (F-L1, F-L2)."""
import pytest
from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult


async def _noop(input, ctx):
    return ToolResult(output={})


class TestToolMetadata:
    def test_display_name_defaults_to_name(self):
        t = Tool(name="get_quote", description="Get quote", input_schema={},
                 classification=ToolClassification.READ, handler=_noop)
        assert t.display_name == "get_quote"

    def test_display_name_override(self):
        t = Tool(name="get_quote", description="Get quote", input_schema={},
                 classification=ToolClassification.READ, handler=_noop,
                 display_name="Stock Quote")
        assert t.display_name == "Stock Quote"

    def test_activity_template_default(self):
        t = Tool(name="get_quote", description="Get quote", input_schema={},
                 classification=ToolClassification.READ, handler=_noop)
        assert t.activity_template is None

    def test_activity_template_set(self):
        t = Tool(name="get_quote", description="Get quote", input_schema={},
                 classification=ToolClassification.READ, handler=_noop,
                 activity_template="Fetching quote for {symbol}")
        assert t.activity_template == "Fetching quote for {symbol}"

    def test_api_schema_excludes_metadata(self):
        t = Tool(name="get_quote", description="Get quote", input_schema={},
                 classification=ToolClassification.READ, handler=_noop,
                 display_name="Stock Quote", activity_template="Fetching {symbol}")
        schema = t.to_api_schema()
        assert "display_name" not in schema
        assert "activity_template" not in schema
        assert schema["name"] == "get_quote"


class TestBuiltinToolsHaveMetadata:
    def test_market_tools_have_activity_templates(self):
        from app.lib.agent.builtin_tools import build_builtin_registry
        reg = build_builtin_registry()
        for name in ("get_quote", "get_price_history", "get_watchlist_items"):
            tool = reg.get(name)
            assert tool is not None
            assert tool.activity_template is not None, f"{name} should have activity_template"

    def test_write_tools_have_display_names(self):
        from app.lib.agent.builtin_tools import build_builtin_registry
        reg = build_builtin_registry()
        for name in ("create_watchlist", "add_to_watchlist", "delete_watchlist"):
            tool = reg.get(name)
            assert tool is not None
            assert tool.display_name != name, f"{name} should have a human-friendly display_name"
