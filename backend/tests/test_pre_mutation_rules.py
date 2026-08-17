import json
from unittest.mock import MagicMock, patch

import pytest

from app.lib.agent.config import HarnessConfig
from app.lib.agent.pre_mutation_rules import (
    MutationRule,
    RULES,
    evaluate_pre_mutation_rules,
)
from app.lib.agent.tool_protocol import (
    MutationTrigger,
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)
from app.lib.agent.tool_registry import ToolRegistry


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    choice = MagicMock()
    choice.delta = MagicMock()
    choice.delta.content = content
    choice.delta.tool_calls = tool_calls
    choice.finish_reason = finish_reason
    chunk = MagicMock()
    chunk.choices = [choice]
    chunk.usage = None
    return chunk


def _tool_call(name, arguments):
    call = MagicMock()
    call.index = 0
    call.id = "call-0"
    call.function = MagicMock()
    call.function.name = name
    call.function.arguments = json.dumps(arguments)
    return call


def _agent(tool, trigger):
    from app.lib.agent.harness import InvestmentAgent

    registry = ToolRegistry()
    registry.register(tool)
    registry.freeze()
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = 42
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "Test"
    agent.skill_manager = MagicMock()
    agent.config = HarnessConfig(
        permissions_config={"permissions": {"allow": [tool.name]}}
    )
    agent.registry = registry
    agent.tool_context = ToolContext(
        db=db,
        user_id=1,
        conversation_id=42,
        trigger=trigger,
    )
    return agent


async def _run_tool_turn(agent, tool_name, arguments):
    completion_count = 0

    async def fake_acompletion(**kwargs):
        nonlocal completion_count
        completion_count += 1
        if completion_count == 1:
            call = _tool_call(tool_name, arguments)

            async def _gen():
                yield _make_chunk(tool_calls=[call])
                yield _make_chunk(finish_reason="tool_calls")

            return _gen()

        async def _gen():
            yield _make_chunk(content="Handled")
            yield _make_chunk(finish_reason="stop")

        return _gen()

    events = []
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        async for event in agent.stream_response(
            [{"role": "user", "content": "research earnings"}]
        ):
            events.append(event)
    return events, completion_count


@pytest.mark.asyncio
async def test_unsolicited_view_mutation_without_user_turn_trigger_is_blocked():
    landed = False

    async def save_view(input, ctx):
        nonlocal landed
        landed = True
        return ToolResult(output={"saved": input["name"]})

    tool = Tool(
        name="save_view",
        description="",
        input_schema={
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["name", "content"],
        },
        classification=ToolClassification.WRITE,
        handler=save_view,
    )
    agent = _agent(tool, trigger=None)

    events, completion_count = await _run_tool_turn(
        agent,
        "save_view",
        {"name": "TSLA & IBM Earnings Analysis", "content": "unsolicited"},
    )

    blocked = next(event for event in events if event["type"] == "tool_result")
    output = json.loads(blocked["output"])
    assert output["rule"] == "trigger_provenance"
    assert "trigger_provenance" in output["error"]
    assert landed is False
    assert completion_count > 1


@pytest.mark.asyncio
async def test_invalid_enum_is_blocked_with_violated_rule_named():
    landed = False

    async def update_view(input, ctx):
        nonlocal landed
        landed = True
        return ToolResult(output={"updated": True})

    tool = Tool(
        name="update_view",
        description="",
        input_schema={
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": ["create", "update"],
                }
            },
            "required": ["operation"],
        },
        classification=ToolClassification.WRITE,
        handler=update_view,
    )
    agent = _agent(tool, trigger=MutationTrigger.USER_TURN)

    events, completion_count = await _run_tool_turn(
        agent, "update_view", {"operation": "publish"}
    )

    blocked = next(event for event in events if event["type"] == "tool_result")
    output = json.loads(blocked["output"])
    assert output["rule"] == "enum_domain_validation"
    assert "enum_domain_validation" in output["error"]
    assert landed is False
    assert completion_count > 1


@pytest.mark.asyncio
async def test_read_tool_invalid_enum_still_caught_by_schema():
    """READ tools skip the rule engine, so an invalid enum must still be
    caught at schema validation rather than silently passing through."""
    landed = False

    async def get_report(input, ctx):
        nonlocal landed
        landed = True
        return ToolResult(output={"report": input["kind"]})

    tool = Tool(
        name="get_report",
        description="",
        input_schema={
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": ["daily", "weekly"]}},
            "required": ["kind"],
        },
        classification=ToolClassification.READ,
        handler=get_report,
    )
    agent = _agent(tool, trigger=MutationTrigger.USER_TURN)

    events, _ = await _run_tool_turn(agent, "get_report", {"kind": "yearly"})

    assert any(event["type"] == "malformed" for event in events)
    assert landed is False


def test_rule_engine_failure_fails_closed(monkeypatch):
    async def handler(input, ctx):
        return ToolResult(output={"updated": True})

    def explode(tool, tool_input, context):
        raise RuntimeError("engine exploded")

    tool = Tool(
        name="update_view",
        description="",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.WRITE,
        handler=handler,
    )
    context = ToolContext(
        db=MagicMock(),
        user_id=1,
        trigger=MutationTrigger.USER_TURN,
    )
    monkeypatch.setattr(
        "app.lib.agent.pre_mutation_rules.RULES",
        (MutationRule(name="engine_probe", evaluator=explode),),
    )

    violation = evaluate_pre_mutation_rules(tool, {}, context, ToolClassification.WRITE)

    assert violation is not None
    assert violation.rule == "engine_probe"
    assert "failed closed" in violation.message


def test_rules_are_declarative_data():
    assert [rule.name for rule in RULES] == [
        "trigger_provenance",
        "enum_domain_validation",
    ]
