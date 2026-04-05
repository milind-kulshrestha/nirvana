# backend/tests/test_builtin_tools.py
import pytest
from unittest.mock import MagicMock, patch
from app.lib.agent.tool_protocol import ToolContext, ToolResult, ToolClassification
from app.lib.agent.builtin_tools import build_builtin_registry


@pytest.fixture
def ctx():
    db = MagicMock()
    return ToolContext(db=db, user_id=1, conversation_id=1)


def test_registry_has_all_tools():
    reg = build_builtin_registry()
    expected = {
        "get_quote", "get_watchlists", "get_watchlist_items", "get_price_history",
        "get_financial_ratios", "search_symbol", "propose_action", "get_user_memory",
        "create_monitor", "export_report", "query_market_data", "heartbeat", "skill",
    }
    assert expected.issubset(reg.names)


def test_read_tools_classified_correctly():
    reg = build_builtin_registry()
    read_tools = {"get_quote", "get_watchlists", "get_watchlist_items",
                  "get_price_history", "get_financial_ratios", "search_symbol",
                  "get_user_memory", "query_market_data", "skill"}
    for name in read_tools:
        tool = reg.get(name)
        assert tool is not None, f"Missing tool: {name}"
        assert tool.classification == ToolClassification.READ, f"{name} should be READ"


def test_write_tools_classified_correctly():
    reg = build_builtin_registry()
    write_tools = {"propose_action", "create_monitor", "export_report", "heartbeat"}
    for name in write_tools:
        tool = reg.get(name)
        assert tool is not None, f"Missing tool: {name}"
        assert tool.classification == ToolClassification.WRITE, f"{name} should be WRITE"


@pytest.mark.asyncio
async def test_get_quote_handler(ctx):
    reg = build_builtin_registry()
    tool = reg.get("get_quote")
    with patch("app.lib.agent.builtin_tools.get_quote", return_value={"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1000000}):
        with patch("app.lib.agent.builtin_tools.get_ma_200", return_value=145.0):
            result = await tool.handler({"symbol": "AAPL"}, ctx)
    assert not result.is_error
    assert result.output["price"] == 150.0
    assert result.output["ma_200"] == 145.0


@pytest.mark.asyncio
async def test_get_watchlists_handler(ctx):
    mock_watchlist = MagicMock()
    mock_watchlist.id = 1
    mock_watchlist.name = "Tech"
    mock_watchlist.items = [MagicMock(), MagicMock()]
    mock_watchlist.created_at = MagicMock()
    mock_watchlist.created_at.isoformat.return_value = "2026-01-01"
    ctx.db.query.return_value.filter.return_value.all.return_value = [mock_watchlist]

    reg = build_builtin_registry()
    result = await reg.get("get_watchlists").handler({}, ctx)
    assert not result.is_error
    assert result.output[0]["name"] == "Tech"
    assert result.output[0]["item_count"] == 2
