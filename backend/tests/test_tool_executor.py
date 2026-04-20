"""Tests for parallel tool executor (F-H1)."""
import asyncio
import pytest
from unittest.mock import MagicMock
from datetime import datetime, timezone

from app.lib.agent.tool_executor import execute_tool_batch
from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext


async def _slow_read(input: dict, ctx: ToolContext) -> ToolResult:
    """Simulate a slow read tool (200ms)."""
    await asyncio.sleep(0.2)
    return ToolResult(output={"symbol": input["symbol"], "price": 100})


async def _fast_read(input: dict, ctx: ToolContext) -> ToolResult:
    return ToolResult(output={"ok": True})


async def _write_handler(input: dict, ctx: ToolContext) -> ToolResult:
    return ToolResult(output={"created": True})


async def _failing_handler(input: dict, ctx: ToolContext) -> ToolResult:
    raise ValueError("Boom")


@pytest.fixture
def ctx():
    return ToolContext(db=MagicMock(), user_id=1, conversation_id=1)


class TestExecuteToolBatch:
    @pytest.mark.asyncio
    async def test_parallel_reads_faster_than_serial(self, ctx):
        """4 reads at 200ms each should complete in ~200ms, not ~800ms."""
        tools = []
        calls = []
        for i in range(4):
            t = Tool(
                name=f"read_{i}", description="", input_schema={},
                classification=ToolClassification.READ, handler=_slow_read,
            )
            tools.append(t)
            calls.append({"tool": t, "input": {"symbol": f"SYM{i}"}, "tool_use_id": f"id_{i}"})

        start = asyncio.get_event_loop().time()
        results = await execute_tool_batch(calls, ctx, concurrency=4)
        elapsed = asyncio.get_event_loop().time() - start

        assert len(results) == 4
        assert all(not r.is_error for r in results)
        # Parallel: should be ~200ms, not ~800ms. Allow 500ms margin.
        assert elapsed < 0.5, f"Took {elapsed:.2f}s — reads may not be parallel"

    @pytest.mark.asyncio
    async def test_results_preserve_order(self, ctx):
        """Results must come back in the same order as calls, regardless of completion order."""
        async def _delayed(input: dict, ctx: ToolContext) -> ToolResult:
            await asyncio.sleep(input.get("delay", 0))
            return ToolResult(output={"idx": input["idx"]})

        calls = []
        for i, delay in enumerate([0.2, 0.05, 0.1]):
            t = Tool(
                name=f"read_{i}", description="", input_schema={},
                classification=ToolClassification.READ, handler=_delayed,
            )
            calls.append({"tool": t, "input": {"idx": i, "delay": delay}, "tool_use_id": f"id_{i}"})

        results = await execute_tool_batch(calls, ctx, concurrency=4)
        assert [r.output["idx"] for r in results] == [0, 1, 2]

    @pytest.mark.asyncio
    async def test_concurrency_limit_respected(self, ctx):
        """With concurrency=2, only 2 tools should run at once."""
        running = 0
        max_running = 0

        async def _track(input: dict, ctx: ToolContext) -> ToolResult:
            nonlocal running, max_running
            running += 1
            max_running = max(max_running, running)
            await asyncio.sleep(0.1)
            running -= 1
            return ToolResult(output={"ok": True})

        calls = []
        for i in range(6):
            t = Tool(
                name=f"read_{i}", description="", input_schema={},
                classification=ToolClassification.READ, handler=_track,
            )
            calls.append({"tool": t, "input": {}, "tool_use_id": f"id_{i}"})

        await execute_tool_batch(calls, ctx, concurrency=2)
        assert max_running <= 2

    @pytest.mark.asyncio
    async def test_single_call_works(self, ctx):
        """Batch of 1 should still work fine."""
        t = Tool(
            name="read_0", description="", input_schema={},
            classification=ToolClassification.READ, handler=_fast_read,
        )
        results = await execute_tool_batch(
            [{"tool": t, "input": {}, "tool_use_id": "id_0"}], ctx,
        )
        assert len(results) == 1
        assert results[0].output == {"ok": True}

    @pytest.mark.asyncio
    async def test_exception_captured_as_error(self, ctx):
        """A failing tool should return ToolResult with error, not crash the batch."""
        t_ok = Tool(
            name="ok", description="", input_schema={},
            classification=ToolClassification.READ, handler=_fast_read,
        )
        t_fail = Tool(
            name="fail", description="", input_schema={},
            classification=ToolClassification.READ, handler=_failing_handler,
        )
        calls = [
            {"tool": t_ok, "input": {}, "tool_use_id": "id_0"},
            {"tool": t_fail, "input": {}, "tool_use_id": "id_1"},
        ]
        results = await execute_tool_batch(calls, ctx, concurrency=4)
        assert len(results) == 2
        assert not results[0].is_error
        assert results[1].is_error
        assert "Boom" in results[1].error

    @pytest.mark.asyncio
    async def test_empty_batch(self, ctx):
        results = await execute_tool_batch([], ctx)
        assert results == []
