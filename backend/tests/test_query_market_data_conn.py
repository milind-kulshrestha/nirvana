"""query_market_data must not open a *second* DuckDB connection with a different
config than the process already holds.

market_cache keeps a long-lived read-write connection to market_data.duckdb.
Opening a read_only connection to the same file in the same process raises
DuckDB's "Can't open a connection to same database file with a different
configuration than existing connections" — exactly what surfaced in the turn
logs. The tool must share the in-process handle instead.
"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def duckdb_tmp(tmp_path, monkeypatch):
    """Point market_cache at a fresh DuckDB file and reset its singleton, with
    teardown so the process-global connection can't leak into other tests."""
    from app.lib import market_cache

    monkeypatch.setattr(market_cache, "_NIRVANA_DIR", tmp_path)
    monkeypatch.setattr(market_cache, "_DB_PATH", tmp_path / "market_data.duckdb")
    saved = market_cache._connection
    market_cache._connection = None
    yield market_cache
    if market_cache._connection is not None:
        market_cache._connection.close()
    market_cache._connection = saved


def _ctx():
    from app.lib.agent.tool_protocol import ToolContext

    return ToolContext(db=MagicMock(), user_id=1, conversation_id=1)


def test_query_market_data_shares_process_connection(duckdb_tmp):
    from app.lib.agent.builtin_tools import handle_query_market_data

    # market_cache holds a read-write connection first, as in the running sidecar.
    duckdb_tmp._get_connection()

    result = asyncio.run(handle_query_market_data({"query": "SELECT 42 AS x"}, _ctx()))

    assert not result.is_error, result.error
    assert result.output["rows"] == [{"x": 42}]
