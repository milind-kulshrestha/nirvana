# Phase 3: Tool Execution Quality — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Read-only tools execute in parallel, write tools return structured state patches for audit logging, the Tool protocol carries UI/permission metadata, and breakers are extracted per concern.

**Architecture:** The harness tool-execution loop (`harness.py:274-408`) is split into a read-batch path (asyncio.gather with semaphore) and a serial write path. Write tool handlers return an optional `StatePatch` on `ToolResult` that the harness applies + logs in one atomic step. The `Tool` dataclass gains `display_name` and `activity_template` metadata. The single `CircuitBreaker` is replaced with named instances managed by a `BreakerBox`.

**Tech Stack:** Python 3.11, asyncio (Semaphore + gather), dataclasses, pytest + pytest-asyncio

**Test runner:** `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest` (run from `backend/` directory)

---

## Task 1: Parallel Read Executor

**Files:**
- Create: `backend/app/lib/agent/tool_executor.py`
- Test: `backend/tests/test_tool_executor.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_tool_executor.py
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
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_tool_executor.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.lib.agent.tool_executor'`

**Step 3: Write minimal implementation**

```python
# backend/app/lib/agent/tool_executor.py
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
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_tool_executor.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/tool_executor.py backend/tests/test_tool_executor.py
git commit -m "feat(agent): add parallel tool executor with semaphore concurrency (F-H1)"
```

---

## Task 2: Wire Parallel Reads into Harness

**Files:**
- Modify: `backend/app/lib/agent/harness.py:274-408` — split tool loop into read-batch + serial-write paths
- Modify: `backend/app/lib/agent/config.py:37` — add `read_concurrency` knob
- Test: `backend/tests/test_harness_parallel.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_harness_parallel.py
"""Tests for parallel read execution in the harness (F-H1)."""
import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.config import HarnessConfig


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    chunk._hidden_params = None
    return chunk


def _make_tool_call_chunk(index, tool_id, name, args_json):
    """Build a chunk that contains a single tool_call delta."""
    tc = MagicMock()
    tc.index = index
    tc.id = tool_id
    tc.function = MagicMock()
    tc.function.name = name
    tc.function.arguments = args_json
    return _make_chunk(tool_calls=[tc])


class TestHarnessParallelReads:
    @pytest.mark.asyncio
    async def test_consecutive_reads_dispatched_to_batch_executor(self):
        """When the model returns 3 read tool calls, they should hit execute_tool_batch."""
        from app.lib.agent.harness import InvestmentAgent

        execution_log = []

        async def mock_read(input: dict, ctx: ToolContext) -> ToolResult:
            execution_log.append(input["symbol"])
            return ToolResult(output={"price": 100})

        # Model returns 3 read calls, then stops
        call_count = 0

        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                async def _gen():
                    for i in range(3):
                        yield _make_tool_call_chunk(i, f"call_{i}", "get_quote", json.dumps({"symbol": f"SYM{i}"}))
                    yield _make_chunk(finish_reason="tool_calls")
                return _gen()
            else:
                async def _gen():
                    yield _make_chunk(content="Done")
                    yield _make_chunk(finish_reason="stop")
                return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="get_quote", description="", input_schema={"type": "object", "properties": {"symbol": {"type": "string"}}},
            classification=ToolClassification.READ, handler=mock_read,
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "quotes"}]):
                events.append(event)

        # All 3 should have executed
        assert set(execution_log) == {"SYM0", "SYM1", "SYM2"}
        # Results should appear in order
        tool_results = [e for e in events if e["type"] == "tool_result"]
        assert len(tool_results) == 3

    @pytest.mark.asyncio
    async def test_write_tools_still_serial(self):
        """Write tools must NOT be batched — they run one at a time."""
        from app.lib.agent.harness import InvestmentAgent

        order = []

        async def mock_write(input: dict, ctx: ToolContext) -> ToolResult:
            order.append(input.get("name", "w"))
            await asyncio.sleep(0.05)
            return ToolResult(output={"ok": True})

        call_count = 0

        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                async def _gen():
                    yield _make_tool_call_chunk(0, "c0", "create_watchlist", json.dumps({"name": "A"}))
                    yield _make_tool_call_chunk(1, "c1", "create_watchlist", json.dumps({"name": "B"}))
                    yield _make_chunk(finish_reason="tool_calls")
                return _gen()
            else:
                async def _gen():
                    yield _make_chunk(content="Done")
                    yield _make_chunk(finish_reason="stop")
                return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="create_watchlist", description="", input_schema={"type": "object", "properties": {"name": {"type": "string"}}},
            classification=ToolClassification.WRITE, handler=mock_write,
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "create"}]):
                events.append(event)

        # Write tools should have run in order
        assert order == ["A", "B"]
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_parallel.py -v`
Expected: FAIL — reads still serial, no `read_concurrency` in config

**Step 3: Add config knob**

In `backend/app/lib/agent/config.py`, add after line 37 (`tool_breaker_max_total`):

```python
    read_concurrency: int = 4
    """Max concurrent read-only tool executions per batch (F-H1)."""
```

**Step 4: Rewrite the tool execution section of harness.py**

Replace `harness.py` lines 274-408 (the `# Process tool calls` block through the `yield tool_result` block) with a new implementation that:

1. Parses all pending_tool_calls into a list of prepared call dicts
2. Emits `tool_call` events for all of them up front
3. Partitions into read batch vs write/unknown list
4. Runs reads in parallel via `execute_tool_batch`
5. Runs writes serially with permission checks
6. Emits results in original index order

```python
            # Process tool calls ──────────────────────────────────────────
            # 1. Parse and emit tool_call events
            parsed_calls: list[dict] = []
            for idx in sorted(pending_tool_calls.keys()):
                tc = pending_tool_calls[idx]
                tool_name = tc["name"]
                tool_use_id = tc["id"]
                try:
                    tool_input = json.loads(tc["arguments"]) if tc["arguments"] else {}
                except json.JSONDecodeError:
                    tool_input = {}

                yield {
                    "type": "tool_call",
                    "tool": tool_name,
                    "input": tool_input,
                    "tool_use_id": tool_use_id,
                }
                parsed_calls.append({
                    "idx": idx,
                    "name": tool_name,
                    "input": tool_input,
                    "tool_use_id": tool_use_id,
                })

            # 2. Partition into read batch vs serial queue
            read_batch: list[dict] = []   # {"idx", "tool", "input", "tool_use_id"}
            serial_queue: list[dict] = []  # same shape, plus pre-resolved permission info
            results_map: dict[int, str] = {}  # idx -> serialized result

            for pc in parsed_calls:
                tool_name = pc["name"]
                tool_input = pc["input"]

                # Skill deduplication
                if tool_name == "skill":
                    skill_name = tool_input.get("skill", "")
                    if scratchpad.has_executed_skill(skill_name):
                        logger.debug(
                            "Skipping already-executed skill: %s", skill_name,
                            extra=self._log_extra(iteration),
                        )
                        results_map[pc["idx"]] = json.dumps({"skipped": True, "reason": "already_executed"})
                        continue

                # Soft limit check
                query_arg = _extract_query_from_args(tool_input)
                limit_check = scratchpad.can_call_tool(tool_name, query_arg)
                if limit_check.get("warning"):
                    yield {
                        "type": "tool_limit",
                        "tool": tool_name,
                        "warning": limit_check["warning"],
                        "blocked": False,
                    }

                tool = self.registry.get(tool_name)
                if tool is None:
                    results_map[pc["idx"]] = json.dumps({"error": f"Unknown tool: {tool_name}"})
                    tool_breaker.record_failure()
                    yield {
                        "type": "permission_decision",
                        "tool": tool_name,
                        "decision": "deny",
                        "source": "unknown_tool",
                    }
                    continue

                from app.lib.agent.permissions import resolve as resolve_permission, Allow, Ask, Deny
                decision = resolve_permission(tool, tool_input, config=self.config.permissions_config)

                yield {
                    "type": "permission_decision",
                    "tool": tool_name,
                    "decision": "allow" if isinstance(decision, Allow) else ("ask" if isinstance(decision, Ask) else "deny"),
                    "source": decision.source,
                }

                if isinstance(decision, Deny):
                    results_map[pc["idx"]] = json.dumps({"error": f"Tool denied: {decision.message}"})
                    continue
                elif isinstance(decision, Ask):
                    # Ask => propose action (serial by nature)
                    serial_queue.append({**pc, "tool": tool, "decision": "ask"})
                    continue

                # Allow — partition by classification
                if tool.is_read_only:
                    read_batch.append({**pc, "tool": tool})
                else:
                    serial_queue.append({**pc, "tool": tool, "decision": "allow"})

            # 3. Execute read batch in parallel
            if read_batch:
                from app.lib.agent.tool_executor import execute_tool_batch
                batch_results = await execute_tool_batch(
                    [{"tool": rb["tool"], "input": rb["input"], "tool_use_id": rb["tool_use_id"]}
                     for rb in read_batch],
                    self.tool_context,
                    concurrency=self.config.read_concurrency,
                )
                for rb, result_obj in zip(read_batch, batch_results):
                    results_map[rb["idx"]] = str(result_obj)
                    if result_obj.is_error:
                        tool_breaker.record_failure()
                    else:
                        tool_breaker.record_success()

            # 4. Execute serial queue (writes + asks) one at a time
            for sq in serial_queue:
                tool_name = sq["name"]
                tool_input = sq["input"]
                tool = sq["tool"]

                if sq["decision"] == "ask":
                    from app.models.pending_action import PendingAction as PA
                    try:
                        action = PA(
                            user_id=self.tool_context.user_id,
                            conversation_id=self.tool_context.conversation_id,
                            action_type=tool_name,
                            action_payload={"tool_input": tool_input},
                            status="pending",
                        )
                        self.tool_context.db.add(action)
                        self.tool_context.db.commit()
                        self.tool_context.db.refresh(action)
                        yield {
                            "type": "action_proposed",
                            "action_id": action.id,
                            "action_type": tool_name,
                            "description": f"Agent wants to: {tool_name} with {json.dumps(tool_input)}",
                        }
                        results_map[sq["idx"]] = json.dumps({
                            "status": "pending_confirmation",
                            "message": f"Action proposed (ID: {action.id}). Waiting for user confirmation.",
                        })
                        tool_breaker.record_success()
                    except Exception as tool_err:
                        tool_breaker.record_failure()
                        results_map[sq["idx"]] = json.dumps({"error": str(tool_err)})
                        logger.warning(
                            "Failed to propose action for %s: %s", tool_name, tool_err,
                            extra=self._log_extra(iteration),
                        )
                else:
                    # Allow — execute write tool
                    try:
                        if tool_name == "propose_action" and self.conversation_id:
                            tool_input["_conversation_id"] = self.conversation_id
                        result_obj = await tool.handler(tool_input, self.tool_context)
                        results_map[sq["idx"]] = str(result_obj)
                        tool_breaker.record_success()
                    except Exception as tool_err:
                        tool_breaker.record_failure()
                        results_map[sq["idx"]] = json.dumps({"error": str(tool_err)})
                        logger.warning(
                            "Tool %s failed: %s", tool_name, tool_err,
                            extra=self._log_extra(iteration),
                        )

            # 5. Emit results in original index order + record in scratchpad
            for pc in parsed_calls:
                idx = pc["idx"]
                tool_name = pc["name"]
                tool_input = pc["input"]
                tool_use_id = pc["tool_use_id"]
                result = results_map.get(idx, json.dumps({"error": "No result"}))

                query_arg = _extract_query_from_args(tool_input)
                scratchpad.record_tool_call(tool_name, query_arg)
                scratchpad.add_tool_result(tool_name, tool_input, result)

                # propose_action event
                if tool_name == "propose_action":
                    try:
                        result_data = json.loads(result) if isinstance(result, str) else result
                        if isinstance(result_data, dict) and result_data.get("requires_confirmation"):
                            yield {
                                "type": "action_proposed",
                                "action_id": result_data["pending_action_id"],
                                "description": result_data["description"],
                                "action_type": result_data["action_type"],
                            }
                    except (json.JSONDecodeError, KeyError):
                        pass

                yield {
                    "type": "tool_result",
                    "tool": tool_name,
                    "output": result,
                    "tool_use_id": tool_use_id,
                }
```

**Step 5: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_parallel.py tests/test_harness_litellm.py -v`
Expected: all PASS

**Step 6: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/app/lib/agent/config.py backend/tests/test_harness_parallel.py
git commit -m "feat(agent): wire parallel read execution into harness loop (F-H1)"
```

---

## Task 3: State Patch on ToolResult

**Files:**
- Modify: `backend/app/lib/agent/tool_protocol.py:28-43` — add `state_patch` field to `ToolResult`
- Create: `backend/app/lib/agent/state_patch.py` — `StatePatch` dataclass
- Test: `backend/tests/test_state_patch.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_state_patch.py
"""Tests for StatePatch data contract (F-H2)."""
import pytest

from app.lib.agent.state_patch import StatePatch, PatchOp


class TestStatePatch:
    def test_create_add_patch(self):
        patch = StatePatch(
            op=PatchOp.ADD,
            entity="watchlist_item",
            payload={"watchlist_id": 1, "symbol": "AAPL"},
        )
        assert patch.op == PatchOp.ADD
        assert patch.entity == "watchlist_item"
        assert patch.payload["symbol"] == "AAPL"
        assert patch.before is None

    def test_create_remove_patch(self):
        patch = StatePatch(
            op=PatchOp.REMOVE,
            entity="watchlist_item",
            before={"watchlist_id": 1, "symbol": "AAPL"},
        )
        assert patch.op == PatchOp.REMOVE
        assert patch.before["symbol"] == "AAPL"

    def test_create_update_patch(self):
        patch = StatePatch(
            op=PatchOp.UPDATE,
            entity="watchlist",
            before={"name": "Old"},
            payload={"name": "New"},
        )
        assert patch.op == PatchOp.UPDATE

    def test_to_log_dict(self):
        patch = StatePatch(
            op=PatchOp.ADD,
            entity="watchlist_item",
            payload={"symbol": "AAPL"},
            before=None,
        )
        d = patch.to_log_dict()
        assert d["op"] == "add"
        assert d["entity"] == "watchlist_item"
        assert d["after"] == {"symbol": "AAPL"}
        assert d["before"] is None


class TestToolResultWithPatch:
    def test_tool_result_has_state_patch(self):
        from app.lib.agent.tool_protocol import ToolResult
        patch = StatePatch(op=PatchOp.ADD, entity="watchlist_item", payload={"symbol": "AAPL"})
        result = ToolResult(output={"ok": True}, state_patch=patch)
        assert result.state_patch is not None
        assert result.state_patch.op == PatchOp.ADD

    def test_tool_result_patch_defaults_to_none(self):
        from app.lib.agent.tool_protocol import ToolResult
        result = ToolResult(output={"ok": True})
        assert result.state_patch is None

    def test_tool_result_str_ignores_patch(self):
        """Serialization should not include the patch — it's internal metadata."""
        from app.lib.agent.tool_protocol import ToolResult
        patch = StatePatch(op=PatchOp.ADD, entity="test", payload={"x": 1})
        result = ToolResult(output={"ok": True}, state_patch=patch)
        assert "state_patch" not in str(result)
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_state_patch.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.lib.agent.state_patch'`

**Step 3: Write implementation**

```python
# backend/app/lib/agent/state_patch.py
"""Structured state patch for write-tool results (F-H2).

Write tools return a StatePatch describing the intended mutation.
The harness applies the patch and logs it to the state_log in one step.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PatchOp(Enum):
    ADD = "add"
    REMOVE = "remove"
    UPDATE = "update"


@dataclass(frozen=True)
class StatePatch:
    """Describes a single state mutation proposed by a write tool."""

    op: PatchOp
    entity: str  # e.g. "watchlist_item", "watchlist", "portfolio_position"
    payload: dict[str, Any] | None = None  # after-state / new data
    before: dict[str, Any] | None = None  # before-state (for audit)

    def to_log_dict(self) -> dict:
        """Serialize for state_log.before_json / after_json."""
        return {
            "op": self.op.value,
            "entity": self.entity,
            "before": self.before,
            "after": self.payload,
        }
```

**Step 4: Add `state_patch` field to ToolResult**

In `backend/app/lib/agent/tool_protocol.py`, change the `ToolResult` class (lines 28-43):

Replace:
```python
@dataclass
class ToolResult:
    """Structured result from a tool execution."""
    output: Any = None
    error: str | None = None

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def __str__(self) -> str:
        if self.error:
            return f"Error: {self.error}"
        if isinstance(self.output, str):
            return self.output
        return json.dumps(self.output, indent=2, default=str)
```

With:
```python
@dataclass
class ToolResult:
    """Structured result from a tool execution."""
    output: Any = None
    error: str | None = None
    state_patch: Any = None  # Optional[StatePatch] — typed as Any to avoid circular import

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def __str__(self) -> str:
        if self.error:
            return f"Error: {self.error}"
        if isinstance(self.output, str):
            return self.output
        return json.dumps(self.output, indent=2, default=str)
```

**Step 5: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_state_patch.py -v`
Expected: all PASS

**Step 6: Run full suite for regressions**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/ -v --tb=short`
Expected: all PASS

**Step 7: Commit**

```bash
git add backend/app/lib/agent/state_patch.py backend/app/lib/agent/tool_protocol.py backend/tests/test_state_patch.py
git commit -m "feat(agent): add StatePatch data contract and wire into ToolResult (F-H2)"
```

---

## Task 4: Harness Logs State Patches

**Files:**
- Modify: `backend/app/lib/agent/harness.py` — after write-tool execution, if `result_obj.state_patch` exists, log it to state_log
- Test: `backend/tests/test_harness_patch_logging.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_harness_patch_logging.py
"""Tests for harness state_patch -> state_log integration (F-H2)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch, call

from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.state_patch import StatePatch, PatchOp
from app.lib.agent.config import HarnessConfig


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    chunk._hidden_params = None
    return chunk


class TestHarnessPatchLogging:
    @pytest.mark.asyncio
    async def test_write_tool_patch_logged_to_state_log(self):
        """When a write tool returns a state_patch, the harness should call state_log.record."""
        from app.lib.agent.harness import InvestmentAgent

        async def mock_write(input: dict, ctx: ToolContext) -> ToolResult:
            return ToolResult(
                output={"message": "Added AAPL"},
                state_patch=StatePatch(
                    op=PatchOp.ADD,
                    entity="watchlist_item",
                    payload={"watchlist_id": 1, "symbol": "AAPL"},
                ),
            )

        call_count = 0
        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                tc = MagicMock()
                tc.index = 0
                tc.id = "c0"
                tc.function = MagicMock()
                tc.function.name = "add_to_watchlist"
                tc.function.arguments = json.dumps({"watchlist_id": 1, "symbol": "AAPL"})
                async def _gen():
                    yield _make_chunk(tool_calls=[tc])
                    yield _make_chunk(finish_reason="tool_calls")
                return _gen()
            else:
                async def _gen():
                    yield _make_chunk(content="Done")
                    yield _make_chunk(finish_reason="stop")
                return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="add_to_watchlist", description="", input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.WRITE, handler=mock_write,
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]), \
             patch("app.lib.agent.state_log.record") as mock_log:

            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 42
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=42)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "add"}]):
                events.append(event)

        mock_log.assert_called_once()
        log_kwargs = mock_log.call_args
        assert log_kwargs.kwargs["action_type"] == "add_to_watchlist"
        assert log_kwargs.kwargs["after_snapshot"]["op"] == "add"

    @pytest.mark.asyncio
    async def test_read_tool_no_patch_no_log(self):
        """Read tools without state_patch should NOT trigger state_log."""
        from app.lib.agent.harness import InvestmentAgent

        async def mock_read(input: dict, ctx: ToolContext) -> ToolResult:
            return ToolResult(output={"price": 100})

        call_count = 0
        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                tc = MagicMock()
                tc.index = 0
                tc.id = "c0"
                tc.function = MagicMock()
                tc.function.name = "get_quote"
                tc.function.arguments = json.dumps({"symbol": "AAPL"})
                async def _gen():
                    yield _make_chunk(tool_calls=[tc])
                    yield _make_chunk(finish_reason="tool_calls")
                return _gen()
            else:
                async def _gen():
                    yield _make_chunk(content="Done")
                    yield _make_chunk(finish_reason="stop")
                return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="get_quote", description="", input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ, handler=mock_read,
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]), \
             patch("app.lib.agent.state_log.record") as mock_log:

            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            async for _ in agent.stream_response([{"role": "user", "content": "quote"}]):
                pass

        mock_log.assert_not_called()
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_patch_logging.py -v`
Expected: FAIL — harness doesn't check `state_patch` or call `state_log.record`

**Step 3: Add patch logging to harness**

In `harness.py`, in the serial write execution block (the `else` branch under `sq["decision"] == "allow"`), after `result_obj = await tool.handler(...)` and `results_map[sq["idx"]] = str(result_obj)`, add:

```python
                        # Log state patch if present (F-H2)
                        if hasattr(result_obj, 'state_patch') and result_obj.state_patch is not None:
                            from app.lib.agent import state_log
                            state_log.record(
                                self.tool_context.db,
                                user_id=self.tool_context.user_id,
                                conversation_id=self.conversation_id,
                                action_type=tool_name,
                                before_snapshot=result_obj.state_patch.to_log_dict().get("before"),
                                after_snapshot=result_obj.state_patch.to_log_dict(),
                                source="harness",
                            )
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_patch_logging.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/tests/test_harness_patch_logging.py
git commit -m "feat(agent): log state patches from write tools to state_log (F-H2)"
```

---

## Task 5: Protocol Metadata on Tool

**Files:**
- Modify: `backend/app/lib/agent/tool_protocol.py:48-72` — add `display_name`, `activity_template` fields to `Tool`
- Modify: `backend/app/lib/agent/builtin_tools.py:626-661` — set metadata for each registered tool
- Test: `backend/tests/test_tool_protocol_metadata.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_tool_protocol_metadata.py
"""Tests for Tool protocol metadata (F-L1, F-L2)."""
import pytest

from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult


async def _noop(input, ctx):
    return ToolResult(output={})


class TestToolMetadata:
    def test_display_name_defaults_to_name(self):
        t = Tool(
            name="get_quote", description="Get quote",
            input_schema={}, classification=ToolClassification.READ,
            handler=_noop,
        )
        assert t.display_name == "get_quote"

    def test_display_name_override(self):
        t = Tool(
            name="get_quote", description="Get quote",
            input_schema={}, classification=ToolClassification.READ,
            handler=_noop,
            display_name="Stock Quote",
        )
        assert t.display_name == "Stock Quote"

    def test_activity_template_default(self):
        t = Tool(
            name="get_quote", description="Get quote",
            input_schema={}, classification=ToolClassification.READ,
            handler=_noop,
        )
        assert t.activity_template is None

    def test_activity_template_set(self):
        t = Tool(
            name="get_quote", description="Get quote",
            input_schema={}, classification=ToolClassification.READ,
            handler=_noop,
            activity_template="Fetching quote for {symbol}",
        )
        assert t.activity_template == "Fetching quote for {symbol}"

    def test_api_schema_excludes_metadata(self):
        """API schema (sent to LLM) should NOT include display_name/activity_template."""
        t = Tool(
            name="get_quote", description="Get quote",
            input_schema={}, classification=ToolClassification.READ,
            handler=_noop,
            display_name="Stock Quote",
            activity_template="Fetching {symbol}",
        )
        schema = t.to_api_schema()
        assert "display_name" not in schema
        assert "activity_template" not in schema
        assert schema["name"] == "get_quote"


class TestBuiltinToolsHaveMetadata:
    def test_market_tools_have_activity_templates(self):
        from app.lib.agent.builtin_tools import build_builtin_registry
        reg = build_builtin_registry()
        # Key market tools should have activity templates
        for name in ("get_quote", "get_price_history", "get_watchlist_items"):
            tool = reg.get(name)
            assert tool is not None
            assert tool.activity_template is not None, f"{name} should have activity_template"

    def test_write_tools_have_display_names(self):
        from app.lib.agent.builtin_tools import build_builtin_registry
        reg = build_builtin_registry()
        for name in ("create_watchlist", "add_to_watchlist", "delete_watchlist"):
            tool = reg.get(name)
            assert tool is not None
            assert tool.display_name != name, f"{name} should have a human-friendly display_name"
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_tool_protocol_metadata.py -v`
Expected: FAIL — `Tool` has no `display_name` or `activity_template` attribute

**Step 3: Add metadata fields to Tool**

In `backend/app/lib/agent/tool_protocol.py`, replace the `Tool` dataclass (lines 48-71):

```python
@dataclass
class Tool:
    """A single agent tool with behavioral metadata (P1)."""
    name: str
    description: str
    input_schema: dict
    classification: ToolClassification
    handler: ToolHandler
    max_result_tokens: int = 4000
    display_name: str | None = None
    activity_template: str | None = None  # e.g. "Fetching quote for {symbol}"

    def __post_init__(self):
        if self.display_name is None:
            self.display_name = self.name

    @property
    def is_read_only(self) -> bool:
        return self.classification == ToolClassification.READ

    @property
    def is_destructive(self) -> bool:
        return self.classification == ToolClassification.DESTRUCTIVE

    def to_api_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }
```

**Step 4: Add metadata to builtin tool registration**

In `backend/app/lib/agent/builtin_tools.py`, replace the `tool_specs` list (lines 626-650) with a version that includes metadata:

```python
    # (name, handler, classification, display_name, activity_template) tuples
    tool_specs = [
        ("get_quote", handle_get_quote, ToolClassification.READ,
         "Stock Quote", "Fetching quote for {symbol}"),
        ("get_watchlists", handle_get_watchlists, ToolClassification.READ,
         "Watchlists", "Loading your watchlists"),
        ("get_watchlist_items", handle_get_watchlist_items, ToolClassification.READ,
         "Watchlist Items", "Fetching watchlist stocks"),
        ("get_price_history", handle_get_price_history, ToolClassification.READ,
         "Price History", "Loading price history for {symbol}"),
        ("get_financial_ratios", handle_get_financial_ratios, ToolClassification.READ,
         "Financial Ratios", "Fetching ratios for {symbol}"),
        ("search_symbol", handle_search_symbol, ToolClassification.READ,
         "Symbol Search", "Searching for {query}"),
        ("get_user_memory", handle_get_user_memory, ToolClassification.READ,
         "User Memory", "Recalling your preferences"),
        ("query_market_data", handle_query_market_data, ToolClassification.READ,
         "Market Data Query", "Running market data query"),
        ("skill", handle_skill, ToolClassification.READ,
         "Skill", "Loading skill {skill}"),
        ("heartbeat", handle_heartbeat, ToolClassification.WRITE,
         "Heartbeat", None),
        ("propose_action", handle_propose_action, ToolClassification.WRITE,
         "Propose Action", None),
        ("create_monitor", handle_create_monitor, ToolClassification.WRITE,
         "Create Monitor", "Setting up monitor for {symbol}"),
        ("export_report", handle_export_report, ToolClassification.WRITE,
         "Export Report", "Exporting report: {title}"),
        ("create_watchlist", handle_create_watchlist, ToolClassification.WRITE,
         "Create Watchlist", "Creating watchlist: {name}"),
        ("add_to_watchlist", handle_add_to_watchlist, ToolClassification.WRITE,
         "Add to Watchlist", "Adding {symbol} to watchlist"),
        ("remove_from_watchlist", handle_remove_from_watchlist, ToolClassification.WRITE,
         "Remove from Watchlist", "Removing {symbol} from watchlist"),
        ("delete_watchlist", handle_delete_watchlist, ToolClassification.DESTRUCTIVE,
         "Delete Watchlist", "Deleting watchlist"),
        ("get_etf_snapshot", handle_get_etf_snapshot, ToolClassification.READ,
         "ETF Snapshot", "Loading ETF dashboard"),
        ("get_etf_holdings", handle_get_etf_holdings, ToolClassification.READ,
         "ETF Holdings", "Fetching holdings for {symbol}"),
        ("add_etf_symbol", handle_add_etf_symbol, ToolClassification.WRITE,
         "Add ETF Symbol", "Adding {symbol} to ETF dashboard"),
        ("remove_etf_symbol", handle_remove_etf_symbol, ToolClassification.WRITE,
         "Remove ETF Symbol", "Removing {symbol} from ETF dashboard"),
        ("get_portfolio_positions", handle_get_portfolio_positions, ToolClassification.READ,
         "Portfolio Positions", "Loading portfolio positions"),
        ("get_portfolio_summary", handle_get_portfolio_summary, ToolClassification.READ,
         "Portfolio Summary", "Calculating portfolio summary"),
    ]

    for name, handler, classification, display, template in tool_specs:
        defn = defs[name]
        registry.register(Tool(
            name=name,
            description=defn["description"],
            input_schema=defn["input_schema"],
            classification=classification,
            handler=handler,
            display_name=display,
            activity_template=template,
        ))
```

**Step 5: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_tool_protocol_metadata.py tests/test_builtin_tools.py -v`
Expected: all PASS

**Step 6: Commit**

```bash
git add backend/app/lib/agent/tool_protocol.py backend/app/lib/agent/builtin_tools.py backend/tests/test_tool_protocol_metadata.py
git commit -m "feat(agent): add display_name and activity_template to Tool protocol (F-L1/F-L2)"
```

---

## Task 6: Emit Activity Events in Harness

**Files:**
- Modify: `backend/app/lib/agent/harness.py` — emit `tool_activity` event using `activity_template`
- Test: `backend/tests/test_harness_activity_events.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_harness_activity_events.py
"""Tests for activity_template events in harness (F-L1)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.config import HarnessConfig


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    chunk._hidden_params = None
    return chunk


class TestActivityEvents:
    @pytest.mark.asyncio
    async def test_tool_call_event_includes_activity(self):
        """tool_call events should include activity_text when template is set."""
        from app.lib.agent.harness import InvestmentAgent

        async def mock_read(input: dict, ctx: ToolContext) -> ToolResult:
            return ToolResult(output={"price": 100})

        call_count = 0
        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                tc = MagicMock()
                tc.index = 0
                tc.id = "c0"
                tc.function = MagicMock()
                tc.function.name = "get_quote"
                tc.function.arguments = json.dumps({"symbol": "AAPL"})
                async def _gen():
                    yield _make_chunk(tool_calls=[tc])
                    yield _make_chunk(finish_reason="tool_calls")
                return _gen()
            else:
                async def _gen():
                    yield _make_chunk(content="Done")
                    yield _make_chunk(finish_reason="stop")
                return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="get_quote", description="", input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ, handler=mock_read,
            activity_template="Fetching quote for {symbol}",
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "quote"}]):
                events.append(event)

        tool_call_events = [e for e in events if e["type"] == "tool_call"]
        assert len(tool_call_events) == 1
        assert tool_call_events[0]["activity_text"] == "Fetching quote for AAPL"

    @pytest.mark.asyncio
    async def test_missing_template_gives_none(self):
        """Tools without activity_template should have activity_text: None."""
        from app.lib.agent.harness import InvestmentAgent

        async def mock_handler(input: dict, ctx: ToolContext) -> ToolResult:
            return ToolResult(output={"ok": True})

        call_count = 0
        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                tc = MagicMock()
                tc.index = 0
                tc.id = "c0"
                tc.function = MagicMock()
                tc.function.name = "heartbeat"
                tc.function.arguments = json.dumps({"action": "view"})
                async def _gen():
                    yield _make_chunk(tool_calls=[tc])
                    yield _make_chunk(finish_reason="tool_calls")
                return _gen()
            else:
                async def _gen():
                    yield _make_chunk(content="Done")
                    yield _make_chunk(finish_reason="stop")
                return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="heartbeat", description="", input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.WRITE, handler=mock_handler,
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "heartbeat"}]):
                events.append(event)

        tool_call_events = [e for e in events if e["type"] == "tool_call"]
        assert tool_call_events[0].get("activity_text") is None
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_activity_events.py -v`
Expected: FAIL — `tool_call` events don't have `activity_text` key

**Step 3: Add activity_text to tool_call events**

In `harness.py`, in the tool_call event emission section (inside the `parsed_calls` loop), after building the tool_call event dict, look up the tool and resolve the activity template:

Replace the `yield {"type": "tool_call", ...}` block with:

```python
                # Resolve activity template
                activity_text = None
                tool_obj = self.registry.get(tool_name)
                if tool_obj and tool_obj.activity_template:
                    try:
                        activity_text = tool_obj.activity_template.format(**tool_input)
                    except (KeyError, IndexError):
                        activity_text = tool_obj.activity_template

                yield {
                    "type": "tool_call",
                    "tool": tool_name,
                    "input": tool_input,
                    "tool_use_id": tool_use_id,
                    "activity_text": activity_text,
                }
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_activity_events.py tests/test_harness_litellm.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/tests/test_harness_activity_events.py
git commit -m "feat(agent): emit activity_text in tool_call events from activity_template (F-L1)"
```

---

## Task 7: BreakerBox — Named Circuit Breakers

**Files:**
- Create: `backend/app/lib/agent/breaker_box.py`
- Modify: `backend/app/lib/agent/circuit_breaker.py` — no changes needed (reused as-is)
- Test: `backend/tests/test_breaker_box.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_breaker_box.py
"""Tests for BreakerBox — named circuit breakers per concern (F-M1)."""
import pytest

from app.lib.agent.breaker_box import BreakerBox


class TestBreakerBox:
    def test_get_creates_breaker_on_first_access(self):
        box = BreakerBox()
        b = box.get("tool")
        assert b is not None
        assert b.consecutive_failures == 0

    def test_get_returns_same_instance(self):
        box = BreakerBox()
        b1 = box.get("tool")
        b2 = box.get("tool")
        assert b1 is b2

    def test_independent_breakers(self):
        box = BreakerBox()
        tool_b = box.get("tool")
        perm_b = box.get("permission")
        tool_b.record_failure()
        assert tool_b.consecutive_failures == 1
        assert perm_b.consecutive_failures == 0

    def test_any_tripped_returns_true_when_one_trips(self):
        box = BreakerBox(max_consecutive=2, max_total=5)
        b = box.get("tool")
        b.record_failure()
        b.record_failure()
        assert box.any_tripped() is True

    def test_any_tripped_false_when_none_tripped(self):
        box = BreakerBox()
        box.get("tool").record_success()
        assert box.any_tripped() is False

    def test_custom_thresholds(self):
        box = BreakerBox(max_consecutive=1, max_total=2)
        b = box.get("test")
        b.record_failure()
        assert b.should_stop() is True

    def test_names_lists_registered_breakers(self):
        box = BreakerBox()
        box.get("tool")
        box.get("permission")
        assert set(box.names) == {"tool", "permission"}
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_breaker_box.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.lib.agent.breaker_box'`

**Step 3: Write implementation**

```python
# backend/app/lib/agent/breaker_box.py
"""Named circuit breaker collection (F-M1).

Provides independent CircuitBreaker instances per concern (tool failures,
permission errors, compaction failures, etc.) so one failing subsystem
doesn't mask or suppress another.
"""
from __future__ import annotations

from app.lib.agent.circuit_breaker import CircuitBreaker


class BreakerBox:
    """Lazily-created collection of named circuit breakers."""

    def __init__(
        self,
        *,
        max_consecutive: int = 3,
        max_total: int = 10,
    ):
        self._max_consecutive = max_consecutive
        self._max_total = max_total
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, name: str) -> CircuitBreaker:
        """Return the breaker for *name*, creating it if needed."""
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(
                max_consecutive=self._max_consecutive,
                max_total=self._max_total,
            )
        return self._breakers[name]

    def any_tripped(self) -> bool:
        """True if any breaker has tripped."""
        return any(b.should_stop() for b in self._breakers.values())

    @property
    def names(self) -> set[str]:
        return set(self._breakers.keys())
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_breaker_box.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/breaker_box.py backend/tests/test_breaker_box.py
git commit -m "feat(agent): add BreakerBox for per-concern circuit breakers (F-M1)"
```

---

## Task 8: Wire BreakerBox into Harness

**Files:**
- Modify: `backend/app/lib/agent/harness.py:190-193,410-416` — replace single `CircuitBreaker` with `BreakerBox`
- Test: `backend/tests/test_harness_breaker_box.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_harness_breaker_box.py
"""Tests for BreakerBox integration in harness (F-M1)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.config import HarnessConfig


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    chunk._hidden_params = None
    return chunk


class TestHarnessBreakerBox:
    @pytest.mark.asyncio
    async def test_tool_breaker_stops_after_consecutive_failures(self):
        """Tool failures should trip the 'tool' breaker and stop the loop."""
        from app.lib.agent.harness import InvestmentAgent

        async def failing_handler(input: dict, ctx: ToolContext) -> ToolResult:
            raise RuntimeError("always fails")

        call_count = 0
        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            tc = MagicMock()
            tc.index = 0
            tc.id = f"c{call_count}"
            tc.function = MagicMock()
            tc.function.name = "bad_tool"
            tc.function.arguments = "{}"
            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")
            return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="bad_tool", description="", input_schema={},
            classification=ToolClassification.READ, handler=failing_handler,
        ))
        registry.freeze()

        config = HarnessConfig(tool_breaker_max_consecutive=2, tool_breaker_max_total=5)

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = config
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "run"}]):
                events.append(event)

        error_events = [e for e in events if e["type"] == "error"]
        assert any("tool failures" in e["message"].lower() for e in error_events)
        # Should have stopped well before max_iterations
        assert call_count <= 3
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_breaker_box.py -v`
Expected: May pass if current breaker logic works; test is verifying the BreakerBox replacement works identically

**Step 3: Replace CircuitBreaker with BreakerBox in harness**

In `harness.py`:

1. Replace import: `from app.lib.agent.circuit_breaker import CircuitBreaker` → `from app.lib.agent.breaker_box import BreakerBox`

2. Replace line 190-193:
```python
        tool_breaker = CircuitBreaker(
            max_consecutive=self.config.tool_breaker_max_consecutive,
            max_total=self.config.tool_breaker_max_total,
        )
```
With:
```python
        breakers = BreakerBox(
            max_consecutive=self.config.tool_breaker_max_consecutive,
            max_total=self.config.tool_breaker_max_total,
        )
        tool_breaker = breakers.get("tool")
```

3. Replace the circuit breaker check (around line 410-416):
```python
            if tool_breaker.should_stop():
                yield {
                    "type": "error",
                    "message": "Too many tool failures — stopping to avoid a loop.",
                }
                return
```
With:
```python
            if breakers.any_tripped():
                yield {
                    "type": "error",
                    "message": "Too many tool failures — stopping to avoid a loop.",
                }
                return
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_breaker_box.py tests/test_harness_litellm.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/tests/test_harness_breaker_box.py
git commit -m "feat(agent): replace single CircuitBreaker with BreakerBox in harness (F-M1)"
```

---

## Task 9: Full Regression Suite + Status Update

**Files:**
- No new files
- Modify: `docs/plans/2026-04-17-agentic-harness-primitive-adoption.md` — update Phase 3 status

**Step 1: Run full test suite**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/ -v --tb=short`
Expected: all PASS

Fix any regressions by adjusting assertions in existing tests that may have been affected by the new `activity_text` field on tool_call events or the `state_patch` field on `ToolResult`.

**Step 2: Update status table**

In `docs/plans/2026-04-17-agentic-harness-primitive-adoption.md`, update the Phase 3 row:

```
| 3 — Execution Quality | Complete (2026-04-18) | — | — | Parallel read executor; state patches logged; activity templates on all tools; BreakerBox per concern |
```

**Step 3: Commit**

```bash
git add docs/plans/2026-04-17-agentic-harness-primitive-adoption.md
git commit -m "docs: mark Phase 3 complete in adoption plan"
```

If any test fixes were needed:
```bash
git add backend/tests/
git commit -m "test: fix assertions for Phase 3 harness changes"
```

---

## Verification Checklist

After all tasks, confirm these invariants hold:

- [ ] `execute_tool_batch` runs reads concurrently (4 × 200ms reads complete in <500ms)
- [ ] Results from parallel reads arrive in original tool-call order
- [ ] Write tools execute serially, never batched
- [ ] `ToolResult.state_patch` exists; defaults to `None`
- [ ] Harness calls `state_log.record` when a write tool returns a `state_patch`
- [ ] All tools have `display_name` and market tools have `activity_template`
- [ ] `tool_call` events include `activity_text` with template variables resolved
- [ ] `to_api_schema()` does NOT include `display_name` or `activity_template`
- [ ] `BreakerBox` replaced the single `CircuitBreaker`; `breakers.any_tripped()` gates the loop
- [ ] All existing tests pass (no regressions from Phases 0-2)
