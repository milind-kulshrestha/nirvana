"""Tests for harness state_patch -> state_log integration (F-H2)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import (
    MutationTrigger,
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)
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

        # Permission config allows add_to_watchlist so it runs (not Ask)
        config = HarnessConfig(permissions_config={"permissions": {"allow": ["add_to_watchlist"]}})

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.state_log.record") as mock_log:

            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 42
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = config
            agent.registry = registry
            agent.tool_context = ToolContext(
                db=db,
                user_id=1,
                conversation_id=42,
                trigger=MutationTrigger.USER_TURN,
            )

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "add"}]):
                events.append(event)

        mock_log.assert_called_once()
        log_kwargs = mock_log.call_args
        assert log_kwargs.kwargs["action_type"] == "add_to_watchlist"
        assert log_kwargs.kwargs["after_snapshot"]["op"] == "add"
        assert log_kwargs.kwargs["trigger"] == MutationTrigger.USER_TURN

    @pytest.mark.asyncio
    async def test_read_tool_no_patch_no_log(self):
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
