"""A tool failing for missing config surfaces a user-visible notice (#312).

C187: both web_search calls failed with "EXA_API_KEY not configured"; only the
model saw it and the user was never told.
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


async def _run(error):
    from app.lib.agent.harness import InvestmentAgent

    async def handler(input: dict, ctx: ToolContext) -> ToolResult:
        return ToolResult(error=error)

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    registry = ToolRegistry()
    registry.register(
        Tool(
            name="web_search",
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

    calls = 0

    async def fake_acompletion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "w1"
            tc.function = MagicMock()
            tc.function.name = "web_search"
            tc.function.arguments = json.dumps({"query": "q"})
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
        return [
            e async for e in agent.stream_response([{"role": "user", "content": "x"}])
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        "EXA_API_KEY not configured. Set it in ~/.nirvana/config.json or as an environment variable.",
        "FRED API key not configured. Add a free key in Settings -> API Keys.",
    ],
)
async def test_missing_key_error_yields_notice(error):
    events = await _run(error)
    notices = [e for e in events if e["type"] == "notice"]
    assert len(notices) == 1
    assert notices[0]["kind"] == "missing_config"
    assert notices[0]["tool"] == "web_search"
    assert notices[0]["message"] == error


@pytest.mark.asyncio
async def test_ordinary_tool_error_yields_no_notice():
    events = await _run("Symbol ZZZZ not found")
    assert not [e for e in events if e["type"] == "notice"]


def test_stable_prompt_tells_agent_to_state_data_limits():
    from app.lib.agent.prompts import system_layer

    prompt = system_layer()
    assert "## Data Limits" in prompt
    assert "too short" in prompt


def test_stable_prompt_requires_a_visible_plan_for_research():
    """Multi-step research opens with a short plan the user can see (#311)."""
    from app.lib.agent.prompts import system_layer

    prompt = system_layer()
    assert "## Plan First" in prompt
    assert "**Plan**" in prompt
    assert "before your first data tool call" in prompt
