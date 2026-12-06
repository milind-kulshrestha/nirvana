"""Harness spills big tool results to handles (#328): the model gets a receipt,
the UI stream and the verifier keep the full result."""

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

ROWS = [{"date": f"2000-01-{i % 28 + 1:02d}", "value": i} for i in range(400)]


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
async def test_big_result_reaches_model_as_receipt_and_ui_in_full(tmp_path):
    from app.lib.agent.harness import InvestmentAgent

    async def big(input: dict, ctx: ToolContext) -> ToolResult:
        return ToolResult(output={"data": ROWS, "meta": {"symbol": "X"}})

    registry = ToolRegistry()
    registry.register(
        Tool(
            name="big",
            description="",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ,
            handler=big,
        )
    )
    registry.freeze()
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = 55
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "Test"
    agent.skill_manager = MagicMock()
    agent.config = HarnessConfig()
    agent.registry = registry
    agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=55)

    prompts = []
    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1
        prompts.append(json.dumps(kwargs["messages"]))
        if calls == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "b1"
            tc.function = MagicMock()
            tc.function.name = "big"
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

    # UI gets the full result
    result_event = next(e for e in events if e["type"] == "tool_result")
    assert len(json.loads(result_event["output"])["data"]) == 400
    assert result_event["handle"] == "r1"  # persisted with the message (#326)
    # model's second prompt carries the receipt, not 400 rows
    second = prompts[1]
    assert "r1" in second and "400 rows" in second
    assert '\\"value\\": 399' not in second and '"value": 399' not in second
