"""Tests for Tool protocol metadata (F-L1, F-L2)."""

from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult


async def _noop(input, ctx):
    return ToolResult(output={})


class TestToolMetadata:
    def test_display_name_defaults_to_name(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
        )
        assert t.display_name == "get_quote"

    def test_display_name_override(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
            display_name="Stock Quote",
        )
        assert t.display_name == "Stock Quote"

    def test_activity_template_default(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
        )
        assert t.activity_template is None

    def test_activity_template_set(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
            activity_template="Fetching quote for {symbol}",
        )
        assert t.activity_template == "Fetching quote for {symbol}"

    def test_render_hint_default(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
        )
        assert t.render_hint is None

    def test_render_hint_set(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
            render_hint="quote_card",
        )
        assert t.render_hint == "quote_card"

    def test_api_schema_excludes_metadata(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
            display_name="Stock Quote",
            activity_template="Fetching {symbol}",
            render_hint="quote_card",
        )
        schema = t.to_api_schema()
        assert "display_name" not in schema
        assert "activity_template" not in schema
        assert "render_hint" not in schema
        assert schema["name"] == "get_quote"

    def test_affects_resources_default_empty(self):
        t = Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=_noop,
        )
        assert t.affects_resources == ()

    def test_affects_resources_set(self):
        t = Tool(
            name="add_to_watchlist",
            description="Add",
            input_schema={},
            classification=ToolClassification.WRITE,
            handler=_noop,
            affects_resources=("watchlists",),
        )
        assert t.affects_resources == ("watchlists",)


class TestBuiltinToolsHaveMetadata:
    def test_market_tools_have_activity_templates(self):
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        for name in ("get_quote", "get_price_history", "get_watchlist_items"):
            tool = reg.get(name)
            assert tool is not None
            assert tool.activity_template is not None, (
                f"{name} should have activity_template"
            )

    def test_write_tools_have_display_names(self):
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        for name in ("create_watchlist", "add_to_watchlist", "delete_watchlist"):
            tool = reg.get(name)
            assert tool is not None
            assert tool.display_name != name, (
                f"{name} should have a human-friendly display_name"
            )

    def test_render_hints_wired_for_typed_tools(self):
        """Epic #18 P1: tools that emit structured data carry a render_hint;
        unhinted tools fall through to None (raw-JSON fallback on the frontend)."""
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        expected = {
            "query_market_data": "table",
            "get_portfolio_positions": "table",
            "get_watchlist_items": "table",
            "get_price_history": "chart",
            "get_quote": "quote_card",
        }
        for name, hint in expected.items():
            assert reg.get(name).render_hint == hint, f"{name} should hint {hint}"
        # An unhinted tool must stay None.
        assert reg.get("get_watchlists").render_hint is None


class TestToolAffectedResources:
    """GH #22: mutating tools declare the view resource(s) they affect so the
    frontend refreshes the right view after a confirmed action — no name-based
    substring heuristic in the producer/consumer contract."""

    def test_mutating_tools_declare_resources_on_registry(self):
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        expected = {
            "create_watchlist": ("watchlists",),
            "add_to_watchlist": ("watchlists",),
            "remove_from_watchlist": ("watchlists",),
            "delete_watchlist": ("watchlists",),
            "add_etf_symbol": ("etf",),
            "remove_etf_symbol": ("etf",),
            "save_research": ("research",),
            "save_view": ("views",),
        }
        for name, resources in expected.items():
            assert reg.get(name).affects_resources == resources, (
                f"{name} should declare affects_resources={resources}"
            )

    def test_resources_for_tool_helper_maps_known_and_unknown(self):
        from app.lib.agent.builtin_tools import resources_for_tool

        assert resources_for_tool("add_to_watchlist") == ["watchlists"]
        assert resources_for_tool("save_research") == ["research"]
        # An unmapped / non-mutating tool yields no resources (caller refreshes
        # nothing rather than a bogus resource name).
        assert resources_for_tool("get_quote") == []
        assert resources_for_tool("does_not_exist") == []
