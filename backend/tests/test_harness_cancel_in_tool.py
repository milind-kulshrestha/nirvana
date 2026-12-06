"""Cancelling a turn while a tool runs still closes the turn log (#321).

C188: the parent was stopped (or hung) inside delegate_task; its log has no
``cancelled`` and no ``turn_end`` because cancellation was only handled around
the LLM stream.
"""

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest

from app.lib.agent.config import HarnessConfig
from app.lib.agent.tool_protocol import (
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.turn_logger import read_log


def _chunk(tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = None
    chunk.choices[0].delta.reasoning_content = None
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = (
        MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    )
    chunk._hidden_params = None
    return chunk


@pytest.mark.asyncio
async def test_cancel_during_tool_logs_cancelled_and_turn_end(isolate_turn_logs):
    from app.lib.agent.harness import InvestmentAgent

    started = asyncio.Event()

    async def slow(input: dict, ctx: ToolContext) -> ToolResult:
        started.set()
        await asyncio.sleep(3600)
        return ToolResult(output="never")

    registry = ToolRegistry()
    registry.register(
        Tool(
            name="slow",
            description="",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ,
            handler=slow,
        )
    )
    registry.freeze()
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = 4242
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "Test"
    agent.skill_manager = MagicMock()
    agent.config = HarnessConfig()
    agent.registry = registry
    agent.tool_context = ToolContext(db=db, user_id=1)

    async def fake_acompletion(**kwargs):
        tc = MagicMock()
        tc.index = 0
        tc.id = "s1"
        tc.function = MagicMock()
        tc.function.name = "slow"
        tc.function.arguments = json.dumps({})

        async def _gen():
            yield _chunk(tool_calls=[tc])
            yield _chunk(finish_reason="tool_calls")

        return _gen()

    async def consume():
        async for _ in agent.stream_response([{"role": "user", "content": "x"}]):
            pass

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        task = asyncio.create_task(consume())
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    events = read_log(4242, log_dir=isolate_turn_logs)
    assert events[-1]["event"] == "turn_end"
    assert sum(e["event"] == "turn_end" for e in events) == 1
