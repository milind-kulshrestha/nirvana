import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    return chunk


@pytest.mark.asyncio
async def test_stream_yields_token_and_done():
    from app.lib.agent.harness import InvestmentAgent

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="Hello")
            yield _make_chunk(finish_reason="stop")
        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion):
        with patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.skill_manager = MagicMock()
            agent.skill_manager.get_skills_for_prompt.return_value = ""
            from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
            agent.config = DEFAULT_HARNESS_CONFIG

            from app.lib.agent.tool_registry import ToolRegistry
            from app.lib.agent.tool_protocol import ToolContext
            agent.registry = ToolRegistry()
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
                events.append(event)

    types = [e["type"] for e in events]
    assert "token" in types
    assert "done" in types
    assert any(e["content"] == "Hello" for e in events if e["type"] == "token")


@pytest.mark.asyncio
async def test_agent_stops_after_max_iterations():
    """Agent loop should stop after max_iterations even if model keeps calling tools."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG

    call_count = 0

    async def fake_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        tc = MagicMock()
        tc.index = 0
        tc.id = f"call_{call_count}"
        tc.function = MagicMock()
        tc.function.name = "get_quote"
        tc.function.arguments = '{"symbol":"AAPL"}'

        async def _gen():
            yield _make_chunk(tool_calls=[tc])
            yield _make_chunk(finish_reason="tool_calls")
        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion):
        with patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.skill_manager = MagicMock()
            agent.skill_manager.get_skills_for_prompt.return_value = ""
            from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
            agent.config = DEFAULT_HARNESS_CONFIG

            from app.lib.agent.tool_registry import ToolRegistry
            from app.lib.agent.tool_protocol import Tool, ToolContext, ToolClassification, ToolResult
            registry = ToolRegistry()
            async def mock_get_quote(input, ctx):
                return ToolResult(output={"price": 150})
            registry.register(Tool(
                name="get_quote",
                description="Get quote",
                input_schema={"type": "object", "properties": {"symbol": {"type": "string"}}},
                classification=ToolClassification.READ,
                handler=mock_get_quote,
            ))
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
                events.append(event)

    assert call_count <= DEFAULT_HARNESS_CONFIG.max_iterations
    error_events = [e for e in events if e["type"] == "error"]
    assert any("iteration limit" in e["message"].lower() for e in error_events)


def test_harness_loads_permissions_from_config():
    """InvestmentAgent should load permissions_config from config_manager."""
    from app.lib.agent.harness import InvestmentAgent

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    fake_config = {"permissions": {"deny": ["get_quote"]}, "fmp_api_key": "x"}

    with patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
        with patch("app.lib.config_manager.config_manager") as mock_cm:
            mock_cm.get_all.return_value = fake_config
            agent = InvestmentAgent(user_id=1, db=db)

    assert agent.config.permissions_config == fake_config
