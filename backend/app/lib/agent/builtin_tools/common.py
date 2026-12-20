"""Shared constants and batch/envelope helpers for builtin agent tools."""

import asyncio
import logging
from pathlib import Path

from app.lib.agent.tool_protocol import ToolResult

logger = logging.getLogger(__name__)

_NIRVANA_DIR = Path.home() / ".nirvana"
_HEARTBEAT_PATH = _NIRVANA_DIR / "HEARTBEAT.md"


def _get_market_query_connection():
    """Share the process-wide market-cache connection for read-only queries.

    DuckDB forbids opening the same file with a different config in one process,
    and market_cache already holds a read-write handle — so opening a separate
    ``read_only=True`` connection here crashes with "Can't open a connection to
    same database file with a different configuration" (seen in the turn logs).
    ``.cursor()`` shares that handle with isolated query state; the SELECT-only
    guard in ``handle_query_market_data`` stays the real read-only enforcement.
    """
    from app.lib import market_cache

    return market_cache._get_connection().cursor()


# TTL constants matching market_cache.py
_QUOTE_TTL_SECONDS = 900  # 15 minutes
_FUNDAMENTALS_TTL_SECONDS = 86400  # 24 hours

_MAX_BATCH_SYMBOLS = 15
_MAX_BATCH_SERIES = 10
_BATCH_CONCURRENCY = 5


def _normalize_batch_ids(
    single: str | None, batch: list[str] | None, *, cap: int
) -> tuple[bool, list[str]]:
    """Return ``(is_batch, normalized_upper_list)`` with order-preserving dedup."""
    if isinstance(batch, list) and batch:
        seen: set[str] = set()
        out: list[str] = []
        for raw in batch:
            s = str(raw or "").strip().upper()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
        return True, out[:cap]
    if isinstance(single, str) and single.strip():
        return False, [single.strip().upper()]
    return False, []


async def _run_batch(items: list[str], fn):
    sem = asyncio.Semaphore(_BATCH_CONCURRENCY)

    async def _one(item: str):
        async with sem:
            return item, await asyncio.to_thread(fn, item)

    return await asyncio.gather(*(_one(i) for i in items))

def _envelope_result(env: dict) -> ToolResult:
    if env["data"] is None:
        return ToolResult(error=env["meta"].get("error") or "Data unavailable")
    return ToolResult(output=env)
