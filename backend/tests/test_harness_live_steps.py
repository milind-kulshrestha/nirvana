"""Live-step events: thinking + in-progress tool calls (#310).

C186/C187: the model spent 60s+ thinking or streaming a large tool call and the
UI showed nothing, because the harness only forwarded content tokens and
emitted ``tool_call`` once the arguments were complete.
"""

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


def _chunk(content=None, reasoning=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    delta = chunk.choices[0].delta
    delta.content = content
    delta.reasoning_content = reasoning
    delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = (
        MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    )
    chunk._hidden_params = None
    return chunk


def _tc(args, name=None, id=None):
    tc = MagicMock()
    tc.index = 0
    tc.id = id
    tc.function = MagicMock()
    tc.function.name = name
    tc.function.arguments = args
    return tc


def _agent():
    from app.lib.agent.harness import InvestmentAgent

    async def handler(input: dict, ctx: ToolContext) -> ToolResult:
        return ToolResult(output={"ok": True})

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="execute_python",
            description="",
            input_schema={"type": "object", "properties": {}},
            classification=ToolClassification.READ,
            handler=handler,
        )
    )
    registry.freeze()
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
    return agent


async def _run(first_stream):
    agent = _agent()
    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1
        chunks = (
            first_stream
            if calls == 1
            else [_chunk(content="Done"), _chunk(finish_reason="stop")]
        )

        async def _gen():
            for c in chunks:
                yield c

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        return [
            e
            async for e in agent.stream_response([{"role": "user", "content": "x"}])
        ]


@pytest.mark.asyncio
async def test_reasoning_deltas_stream_as_thinking_events():
    events = await _run(
        [
            _chunk(reasoning="Let me think "),
            _chunk(reasoning="about bonds."),
            _chunk(content="Answer"),
            _chunk(finish_reason="stop"),
        ]
    )
    thinking = [e["content"] for e in events if e["type"] == "thinking"]
    assert "".join(thinking) == "Let me think about bonds."
    # thinking is not leaked into the answer text
    assert "".join(e["content"] for e in events if e["type"] == "token") == "Answer"


@pytest.mark.asyncio
async def test_tool_call_start_and_progress_before_tool_call():
    code = "\\n".join(f"x{i} = {i}" for i in range(400))  # escaped newlines, ~4KB
    args = json.dumps({"code": code})
    pieces = [args[i : i + 100] for i in range(0, len(args), 100)]
    stream = [_chunk(tool_calls=[_tc("", name="execute_python", id="t1")])]
    stream += [_chunk(tool_calls=[_tc(p)]) for p in pieces]
    stream += [_chunk(finish_reason="tool_calls")]

    events = await _run(stream)
    types = [e["type"] for e in events]

    start = next(e for e in events if e["type"] == "tool_call_start")
    assert start["tool"] == "execute_python"
    assert start["tool_use_id"] == "t1"
    progress = [e for e in events if e["type"] == "tool_call_progress"]
    assert progress, "large args should emit progress"
    # throttled: far fewer progress events than raw chunks
    assert len(progress) < len(pieces) / 2
    assert progress[-1]["chars"] <= len(args)
    assert progress[-1]["lines"] > 1
    assert all(p["tool_use_id"] == "t1" for p in progress)
    # order: start → progress → final tool_call
    assert types.index("tool_call_start") < types.index("tool_call_progress")
    assert types.index("tool_call_progress") < types.index("tool_call")
