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
        # The single-symbol market tools fold into the stocks composite, which
        # carries a per-operation activity_template dict (#220).
        stocks = reg.get("stocks")
        assert isinstance(stocks.activity_template, dict)
        assert stocks.activity_template["quote"] is not None
        assert stocks.activity_template["history"] is not None
        # The watchlist composite carries a per-operation activity_template dict.
        wl = reg.get("watchlist")
        assert isinstance(wl.activity_template, dict)
        assert wl.activity_template["items"] is not None

    def test_write_tools_have_display_names(self):
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        for name in ("create_monitor", "export_report", "watchlist"):
            tool = reg.get(name)
            assert tool is not None
            assert tool.display_name != name, (
                f"{name} should have a human-friendly display_name"
            )

    def test_render_hints_wired_for_typed_tools(self):
        """Epic #18 P1: tools that emit structured data carry a render_hint;
        unhinted tools fall through to None (raw-JSON fallback on the frontend).
        The stocks composite resolves its hint per operation (#220)."""
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        expected = {
            "get_portfolio": "table",  # merged single read (#221)
            "watchlist": "table",  # composite renders items as a table
        }
        for name, hint in expected.items():
            assert reg.get(name).render_hint == hint, f"{name} should hint {hint}"
        # The stocks composite keeps per-op rendering via dynamic_render_hint —
        # quote_card / chart / table for quote / history / sql, None otherwise —
        # rather than a single static hint.
        stocks = reg.get("stocks")
        assert stocks.render_hint is None
        assert stocks.dynamic_render_hint({"operation": "quote"}) == "quote_card"
        assert stocks.dynamic_render_hint({"operation": "history"}) == "chart"
        assert stocks.dynamic_render_hint({"operation": "sql"}) == "table"
        assert stocks.dynamic_render_hint({"operation": "metrics"}) is None
        # An unhinted tool must stay None.
        assert reg.get("get_user_memory").render_hint is None

    def test_portfolio_folds_to_single_read(self):
        """#221: the two legacy portfolio reads collapse into one get_portfolio
        READ tool; the legacy names are no longer registered."""
        from app.lib.agent.builtin_tools import build_builtin_registry
        from app.lib.agent.tool_protocol import ToolClassification

        reg = build_builtin_registry()
        portfolio = reg.get("get_portfolio")
        assert portfolio is not None
        assert portfolio.classification == ToolClassification.READ
        assert reg.get("get_portfolio_positions") is None
        assert reg.get("get_portfolio_summary") is None


    def test_every_builtin_declares_a_result_model(self):
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        missing = [
            name
            for name in sorted(reg.names)
            if reg.get(name).result_model.__name__ == "UntypedToolResult"
        ]
        assert missing == []


class TestToolAffectedResources:
    """GH #22: mutating tools declare the view resource(s) they affect so the
    frontend refreshes the right view after a confirmed action — no name-based
    substring heuristic in the producer/consumer contract."""

    def test_mutating_tools_declare_resources_on_registry(self):
        from app.lib.agent.builtin_tools import build_builtin_registry

        reg = build_builtin_registry()
        expected = {
            # The watchlist composite (create/add/remove/delete ops) declares the
            # watchlists resource once at the tool level (epic #217).
            "watchlist": ("watchlists",),
            "add_etf_symbol": ("etf",),
            "remove_etf_symbol": ("etf",),
            # save_research/save_view folded into the workspace composite, which
            # declares both surfaces at the tool level (#223).
            "workspace": ("views", "research"),
        }
        for name, resources in expected.items():
            assert reg.get(name).affects_resources == resources, (
                f"{name} should declare affects_resources={resources}"
            )

    def test_resources_for_tool_helper_maps_known_and_unknown(self):
        from app.lib.agent.builtin_tools import resources_for_tool

        # The watchlist composite confirms under action_type="watchlist".
        assert resources_for_tool("watchlist") == ["watchlists"]
        # A workspace save supersedes a same-slug legacy .md, so it refreshes
        # both the views and research surfaces (#223).
        assert resources_for_tool("workspace") == ["views", "research"]
        # An unmapped / non-mutating tool yields no resources (caller refreshes
        # nothing rather than a bogus resource name).
        assert resources_for_tool("get_quote") == []
        assert resources_for_tool("does_not_exist") == []
