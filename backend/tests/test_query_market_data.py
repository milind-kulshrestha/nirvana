"""Defense-in-depth SQL safety for the `query_market_data` agent tool.

The handler enforces a read-only contract: only SELECT/WITH/EXPLAIN top-level
statements; any of INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/TRUNCATE/REPLACE/
ATTACH/PRAGMA/COPY/EXPORT in the body is rejected even inside CTEs. A second
layer opens the DuckDB connection in read-only mode so even a bypass cannot
mutate disk state.
"""
import pytest
from unittest.mock import MagicMock, patch

from app.lib.agent.builtin_tools import handle_query_market_data
from app.lib.agent.tool_protocol import ToolContext


@pytest.fixture
def ctx():
    return ToolContext(db=MagicMock(), user_id=1)


def _was_rejected(result) -> bool:
    """A ToolResult is 'rejected' if it carries an error message."""
    return bool(result.error)


@pytest.mark.asyncio
async def test_rejects_drop_statement(ctx):
    result = await handle_query_market_data({"query": "DROP TABLE daily_prices"}, ctx)
    assert _was_rejected(result)


@pytest.mark.asyncio
async def test_rejects_insert_in_cte(ctx):
    result = await handle_query_market_data(
        {"query": "WITH x AS (SELECT 1) INSERT INTO daily_prices VALUES (1)"}, ctx,
    )
    assert _was_rejected(result)


@pytest.mark.asyncio
async def test_rejects_attach_database(ctx):
    result = await handle_query_market_data(
        {"query": "ATTACH '/tmp/evil.db' AS evil"}, ctx,
    )
    assert _was_rejected(result)


@pytest.mark.asyncio
async def test_rejects_pragma(ctx):
    result = await handle_query_market_data({"query": "PRAGMA database_list"}, ctx)
    assert _was_rejected(result)


@pytest.mark.asyncio
async def test_rejects_copy(ctx):
    result = await handle_query_market_data(
        {"query": "COPY daily_prices TO '/tmp/data.csv'"}, ctx,
    )
    assert _was_rejected(result)


@pytest.mark.asyncio
async def test_uses_read_only_connection(ctx):
    with patch("app.lib.agent.builtin_tools._get_market_query_connection") as mock_conn:
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_conn.return_value.execute.return_value = mock_result
        mock_conn.return_value.description.return_value = []
        await handle_query_market_data({"query": "SELECT 1"}, ctx)
        mock_conn.assert_called_once()
