import pytest
from unittest.mock import MagicMock, patch


@pytest.fixture
def executor():
    from app.lib.agent.tools import ToolExecutor
    db = MagicMock()
    return ToolExecutor(db, user_id=1)


@pytest.mark.asyncio
async def test_rejects_drop_statement(executor):
    result = await executor.execute("query_market_data", {"query": "DROP TABLE daily_prices"})
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_rejects_insert_in_cte(executor):
    result = await executor.execute("query_market_data", {
        "query": "WITH x AS (SELECT 1) INSERT INTO daily_prices VALUES (1)"
    })
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_rejects_attach_database(executor):
    result = await executor.execute("query_market_data", {
        "query": "ATTACH '/tmp/evil.db' AS evil"
    })
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_rejects_pragma(executor):
    result = await executor.execute("query_market_data", {
        "query": "PRAGMA database_list"
    })
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_rejects_copy(executor):
    result = await executor.execute("query_market_data", {
        "query": "COPY daily_prices TO '/tmp/data.csv'"
    })
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_uses_read_only_connection(executor):
    with patch("app.lib.agent.tools._get_readonly_connection") as mock_conn:
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_conn.return_value.execute.return_value = mock_result
        mock_conn.return_value.description.return_value = []
        await executor.execute("query_market_data", {"query": "SELECT 1"})
        mock_conn.assert_called_once()
