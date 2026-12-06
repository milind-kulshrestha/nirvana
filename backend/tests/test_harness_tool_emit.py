"""A running tool can stream progress events to the UI (#322)."""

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


def _chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.reasoning_content = None
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = (
        MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    )
    chunk._hidden_params = None
    return chunk


@pytest.mark.asyncio
async def test_tool_emitted_events_stream_between_call_and_result():
    from app.lib.agent.harness import InvestmentAgent

    async def worker(input: dict, ctx: ToolContext) -> ToolResult:
        ctx.emit({"type": "subagent_step", "child": 0, "status": "started"})
        await asyncio.sleep(0.01)
        ctx.emit({"type": "subagent_step", "child": 0, "status": "done"})
        return ToolResult(output="ok")

    registry = ToolRegistry()
    registry.register(
        Tool(
            name="worker",
            description="",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ,
            handler=worker,
        )
    )
    registry.freeze()
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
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

    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "w1"
            tc.function = MagicMock()
            tc.function.name = "worker"
            tc.function.arguments = json.dumps({})
            chunks = [_chunk(tool_calls=[tc]), _chunk(finish_reason="tool_calls")]
        else:
            chunks = [_chunk(content="ok"), _chunk(finish_reason="stop")]

        async def _gen():
            for c in chunks:
                yield c

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = [
            e async for e in agent.stream_response([{"role": "user", "content": "x"}])
        ]

    types = [e["type"] for e in events]
    steps = [e for e in events if e["type"] == "subagent_step"]
    assert [s["status"] for s in steps] == ["started", "done"]
    assert types.index("tool_call") < types.index("subagent_step")
    last_step = len(types) - 1 - types[::-1].index("subagent_step")
    assert last_step < types.index("tool_result")
    assert agent.tool_context.emit is None  # channel closed after the batch
