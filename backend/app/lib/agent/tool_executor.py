"""Parallel tool executor for the agent harness (F-H1).

Groups read-only calls and runs them via asyncio.gather with a
semaphore-based concurrency limit. Results are returned in the
same order as the input calls.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.lib.agent.tool_protocol import ToolContext, ToolResult

logger = logging.getLogger(__name__)

# Default concurrency for read batches (matches FMP rate-limit headroom)
DEFAULT_CONCURRENCY = 4


async def execute_tool_batch(
    calls: list[dict[str, Any]],
    ctx: ToolContext,
    *,
    concurrency: int = DEFAULT_CONCURRENCY,
) -> list[ToolResult]:
    """Execute a batch of tool calls concurrently with a semaphore.

    Args:
        calls: List of ``{"tool": Tool, "input": dict, "tool_use_id": str}``.
        ctx: Shared tool context.
        concurrency: Max concurrent executions.

    Returns:
        List of ToolResult in the same order as *calls*.
    """
    if not calls:
        return []

    sem = asyncio.Semaphore(concurrency)

    async def _run(call: dict) -> ToolResult:
        async with sem:
            try:
                return await call["tool"].handler(call["input"], ctx)
            except Exception as exc:
                logger.warning("Tool %s failed in batch: %s", call["tool"].name, exc)
                return ToolResult(error=str(exc))

    return list(await asyncio.gather(*(_run(c) for c in calls)))
