"""Tests for write tool auto-confirmation routing (P3)."""
import json
import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = (
        MagicMock(prompt_tokens=10, completion_tokens=5)
        if finish_reason == "stop"
        else None
    )
    return chunk


@pytest.mark.asyncio
async def test_write_tool_emits_action_proposed():
    """A WRITE tool should produce action_proposed event, not execute directly."""
    from app.lib.agent.harness import InvestmentAgent

    call_count = 0

    async def fake_acompletion_multi(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function = MagicMock()
            tc.function.name = "create_monitor"
            tc.function.arguments = json.dumps(
                {"symbol": "AAPL", "condition": "above", "threshold": 200}
            )

            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")

            return _gen()
        else:

            async def _gen():
                yield _make_chunk(
                    content="I've proposed creating a monitor for AAPL."
                )
                yield _make_chunk(finish_reason="stop")

            return _gen()

    # Mock DB for PendingAction creation
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    db.refresh = MagicMock(side_effect=lambda x: setattr(x, "id", 42))

    registry = ToolRegistry()
    handler_called = False

    async def mock_monitor_handler(input, ctx):
        nonlocal handler_called
        handler_called = True
        return ToolResult(output={"monitor_id": 1})

    registry.register(
        Tool(
            name="create_monitor",
            description="Create monitor",
            input_schema={},
            classification=ToolClassification.WRITE,
            handler=mock_monitor_handler,
        )
    )

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)

    with patch(
        "app.lib.agent.harness.litellm.acompletion",
        side_effect=fake_acompletion_multi,
    ):
        with patch(
            "app.lib.agent.harness.fmp_mcp.get_tools",
            new_callable=AsyncMock,
            return_value=[],
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 1
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.registry = registry
            agent.tool_context = ctx
            agent.skill_manager = MagicMock()
            from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
            agent.config = DEFAULT_HARNESS_CONFIG

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "watch AAPL above 200"}]
            ):
                events.append(event)

    event_types = [e["type"] for e in events]
    assert "action_proposed" in event_types
    proposed = next(e for e in events if e["type"] == "action_proposed")
    assert proposed["action_type"] == "create_monitor"
    assert proposed["action_id"] == 42

    # The tool should NOT have been executed directly
    assert not handler_called, "Write tool handler should not be called directly"


@pytest.mark.asyncio
async def test_read_tool_executes_directly():
    """A READ tool should execute immediately, not go through confirmation."""
    from app.lib.agent.harness import InvestmentAgent

    call_count = 0

    async def fake_acompletion_multi(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function = MagicMock()
            tc.function.name = "get_quote"
            tc.function.arguments = json.dumps({"symbol": "AAPL"})

            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")

            return _gen()
        else:

            async def _gen():
                yield _make_chunk(content="AAPL is at $150.")
                yield _make_chunk(finish_reason="stop")

            return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    registry = ToolRegistry()
    handler_called = False

    async def mock_quote_handler(input, ctx):
        nonlocal handler_called
        handler_called = True
        return ToolResult(output={"price": 150})

    registry.register(
        Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=mock_quote_handler,
        )
    )

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)

    with patch(
        "app.lib.agent.harness.litellm.acompletion",
        side_effect=fake_acompletion_multi,
    ):
        with patch(
            "app.lib.agent.harness.fmp_mcp.get_tools",
            new_callable=AsyncMock,
            return_value=[],
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 1
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.registry = registry
            agent.tool_context = ctx
            agent.skill_manager = MagicMock()
            from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
            agent.config = DEFAULT_HARNESS_CONFIG

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quote AAPL"}]
            ):
                events.append(event)

    event_types = [e["type"] for e in events]
    # READ tools should NOT produce action_proposed
    assert "action_proposed" not in event_types
    # Handler should have been called directly
    assert handler_called, "Read tool handler should be called directly"


@pytest.mark.asyncio
async def test_destructive_tool_routes_through_confirmation():
    """A DESTRUCTIVE tool should also go through confirmation."""
    from app.lib.agent.harness import InvestmentAgent

    call_count = 0

    async def fake_acompletion_multi(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function = MagicMock()
            tc.function.name = "delete_watchlist"
            tc.function.arguments = json.dumps({"watchlist_id": 1})

            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")

            return _gen()
        else:

            async def _gen():
                yield _make_chunk(content="Proposed deleting the watchlist.")
                yield _make_chunk(finish_reason="stop")

            return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    db.refresh = MagicMock(side_effect=lambda x: setattr(x, "id", 99))

    registry = ToolRegistry()

    async def mock_delete_handler(input, ctx):
        return ToolResult(output={"deleted": True})

    registry.register(
        Tool(
            name="delete_watchlist",
            description="Delete watchlist",
            input_schema={},
            classification=ToolClassification.DESTRUCTIVE,
            handler=mock_delete_handler,
        )
    )

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)

    with patch(
        "app.lib.agent.harness.litellm.acompletion",
        side_effect=fake_acompletion_multi,
    ):
        with patch(
            "app.lib.agent.harness.fmp_mcp.get_tools",
            new_callable=AsyncMock,
            return_value=[],
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 1
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.registry = registry
            agent.tool_context = ctx
            agent.skill_manager = MagicMock()
            from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
            agent.config = DEFAULT_HARNESS_CONFIG

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "delete my watchlist"}]
            ):
                events.append(event)

    event_types = [e["type"] for e in events]
    assert "action_proposed" in event_types
    proposed = next(e for e in events if e["type"] == "action_proposed")
    assert proposed["action_type"] == "delete_watchlist"
    assert proposed["action_id"] == 99


@pytest.mark.asyncio
async def test_permission_decision_event_emitted_for_read():
    """Every tool call should emit a permission_decision event."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import HarnessConfig

    call_count = 0

    async def fake_acompletion_multi(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function = MagicMock()
            tc.function.name = "get_quote"
            tc.function.arguments = json.dumps({"symbol": "AAPL"})

            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")

            return _gen()
        else:

            async def _gen():
                yield _make_chunk(content="Done.")
                yield _make_chunk(finish_reason="stop")

            return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    registry = ToolRegistry()

    async def mock_quote_handler(input, ctx):
        return ToolResult(output={"price": 150})

    registry.register(
        Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=mock_quote_handler,
        )
    )

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)

    with patch(
        "app.lib.agent.harness.litellm.acompletion",
        side_effect=fake_acompletion_multi,
    ):
        with patch(
            "app.lib.agent.harness.fmp_mcp.get_tools",
            new_callable=AsyncMock,
            return_value=[],
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 1
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.registry = registry
            agent.tool_context = ctx
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quote AAPL"}]
            ):
                events.append(event)

    event_types = [e["type"] for e in events]
    assert "permission_decision" in event_types
    perm_event = next(e for e in events if e["type"] == "permission_decision")
    assert perm_event["tool"] == "get_quote"
    assert perm_event["decision"] == "allow"


@pytest.mark.asyncio
async def test_config_deny_blocks_tool():
    """Config deny list should block tool execution and emit deny decision."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import HarnessConfig

    call_count = 0

    async def fake_acompletion_multi(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function = MagicMock()
            tc.function.name = "get_quote"
            tc.function.arguments = json.dumps({"symbol": "AAPL"})

            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")

            return _gen()
        else:

            async def _gen():
                yield _make_chunk(content="Done.")
                yield _make_chunk(finish_reason="stop")

            return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    registry = ToolRegistry()
    handler_called = False

    async def mock_quote_handler(input, ctx):
        nonlocal handler_called
        handler_called = True
        return ToolResult(output={"price": 150})

    registry.register(
        Tool(
            name="get_quote",
            description="Get quote",
            input_schema={},
            classification=ToolClassification.READ,
            handler=mock_quote_handler,
        )
    )

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)

    with patch(
        "app.lib.agent.harness.litellm.acompletion",
        side_effect=fake_acompletion_multi,
    ):
        with patch(
            "app.lib.agent.harness.fmp_mcp.get_tools",
            new_callable=AsyncMock,
            return_value=[],
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 1
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.registry = registry
            agent.tool_context = ctx
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig(
                permissions_config={"permissions": {"deny": ["get_quote"]}}
            )

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quote AAPL"}]
            ):
                events.append(event)

    event_types = [e["type"] for e in events]
    assert "permission_decision" in event_types
    perm_event = next(e for e in events if e["type"] == "permission_decision")
    assert perm_event["tool"] == "get_quote"
    assert perm_event["decision"] == "deny"
    assert not handler_called, "Denied tool handler should not be called"
