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


def test_new_watchlist_tools_in_registry():
    reg = build_builtin_registry()
    for name in ("create_watchlist", "delete_watchlist", "add_to_watchlist", "remove_from_watchlist"):
        assert reg.get(name) is not None, f"Missing tool: {name}"


def test_delete_watchlist_is_destructive():
    reg = build_builtin_registry()
    assert reg.get("delete_watchlist").classification == ToolClassification.DESTRUCTIVE


def test_watchlist_write_tools_classified():
    reg = build_builtin_registry()
    for name in ("create_watchlist", "add_to_watchlist", "remove_from_watchlist"):
        assert reg.get(name).classification == ToolClassification.WRITE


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
    quote_env = {
        "data": {"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1000000},
        "meta": {"symbol": "AAPL", "as_of": "2026-05-10T00:00:00+00:00",
                 "source": "yfinance", "ttl_seconds": 900, "is_stale": False},
    }
    ma_env = {"data": 145.0, "meta": {"symbol": "AAPL", "source": "cache",
                                       "ttl_seconds": 86400, "is_stale": False,
                                       "as_of": "2026-05-10T00:00:00+00:00"}}
    with patch("app.lib.agent.builtin_tools.market_data.get_quote", return_value=quote_env):
        with patch("app.lib.agent.builtin_tools.market_data.get_ma_200", return_value=ma_env):
            result = await tool.handler({"symbol": "AAPL"}, ctx)
    assert not result.is_error
    assert result.output["data"]["price"] == 150.0
    assert result.output["data"]["ma_200"] == 145.0
    assert result.output["meta"]["symbol"] == "AAPL"
    assert "is_stale" in result.output["meta"]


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


@pytest.mark.asyncio
async def test_create_watchlist_handler(ctx):
    reg = build_builtin_registry()
    existing_query = MagicMock()
    existing_query.filter.return_value.first.return_value = None
    count_query = MagicMock()
    count_query.filter.return_value.scalar.return_value = 0
    ctx.db.query.side_effect = [existing_query, count_query]
    ctx.db.refresh = MagicMock(side_effect=lambda x: setattr(x, 'id', 1))

    result = await reg.get("create_watchlist").handler({"name": "Tech"}, ctx)
    assert not result.is_error
    assert result.output["status"] == "created"
    ctx.db.add.assert_called_once()
    ctx.db.commit.assert_called_once()


@pytest.mark.asyncio
async def test_create_watchlist_is_idempotent_for_existing_name(ctx):
    reg = build_builtin_registry()
    existing = MagicMock()
    existing.id = 7
    existing.name = "Tech"
    existing_query = MagicMock()
    existing_query.filter.return_value.first.return_value = existing
    ctx.db.query.return_value = existing_query

    result = await reg.get("create_watchlist").handler({"name": " tech "}, ctx)
    assert not result.is_error
    assert result.output == {"id": 7, "name": "Tech", "status": "exists"}
    ctx.db.add.assert_not_called()
    ctx.db.commit.assert_not_called()


@pytest.mark.asyncio
async def test_create_watchlist_rejects_empty_name(ctx):
    reg = build_builtin_registry()
    result = await reg.get("create_watchlist").handler({"name": ""}, ctx)
    assert result.is_error
    assert "required" in result.error.lower()


def test_etf_tools_in_registry():
    reg = build_builtin_registry()
    for name in ("get_etf_snapshot", "get_etf_holdings", "add_etf_symbol", "remove_etf_symbol"):
        assert reg.get(name) is not None, f"Missing tool: {name}"


def test_etf_read_tools_classified():
    reg = build_builtin_registry()
    for name in ("get_etf_snapshot", "get_etf_holdings"):
        assert reg.get(name).classification == ToolClassification.READ


def test_etf_write_tools_classified():
    reg = build_builtin_registry()
    for name in ("add_etf_symbol", "remove_etf_symbol"):
        assert reg.get(name).classification == ToolClassification.WRITE
