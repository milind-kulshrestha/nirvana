"""Tests for parallel read execution in the harness (F-H1)."""

import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import (
    MutationTrigger,
    Tool,
    ToolResult,
    ToolClassification,
    ToolContext,
)
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.config import HarnessConfig


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = (
        MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    )
    chunk._hidden_params = None
    return chunk


def _make_tool_call_chunk(index, tool_id, name, args_json):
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

        call_count = 0

        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:

                async def _gen():
                    for i in range(3):
                        yield _make_tool_call_chunk(
                            i,
                            f"call_{i}",
                            "get_quote",
                            json.dumps({"symbol": f"SYM{i}"}),
                        )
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
        registry.register(
            Tool(
                name="get_quote",
                description="",
                input_schema={
                    "type": "object",
                    "properties": {"symbol": {"type": "string"}},
                },
                classification=ToolClassification.READ,
                handler=mock_read,
            )
        )
        registry.freeze()

        with patch(
            "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(
                db=db, user_id=1, trigger=MutationTrigger.USER_TURN
            )

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quotes"}]
            ):
                events.append(event)

        assert set(execution_log) == {"SYM0", "SYM1", "SYM2"}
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
                    yield _make_tool_call_chunk(
                        0, "c0", "create_watchlist", json.dumps({"name": "A"})
                    )
                    yield _make_tool_call_chunk(
                        1, "c1", "create_watchlist", json.dumps({"name": "B"})
                    )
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
        registry.register(
            Tool(
                name="create_watchlist",
                description="",
                input_schema={
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                },
                classification=ToolClassification.WRITE,
                handler=mock_write,
            )
        )
        registry.freeze()

        with patch(
            "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig(
                permissions_config={"permissions": {"allow": ["create_watchlist"]}},
            )
            agent.registry = registry
            agent.tool_context = ToolContext(
                db=db, user_id=1, trigger=MutationTrigger.USER_TURN
            )

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "create"}]
            ):
                events.append(event)

        assert order == ["A", "B"]
