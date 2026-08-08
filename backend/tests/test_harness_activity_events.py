"""Tests for activity_template events in harness (F-L1)."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import (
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


class TestActivityEvents:
    @pytest.mark.asyncio
    async def test_tool_call_event_includes_activity(self):
        """tool_call events should include activity_text when template is set."""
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
        registry.register(
            Tool(
                name="get_quote",
                description="",
                input_schema={"type": "object", "properties": {}},
                classification=ToolClassification.READ,
                handler=mock_read,
                activity_template="Fetching quote for {symbol}",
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
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quote"}]
            ):
                events.append(event)

        tool_call_events = [e for e in events if e["type"] == "tool_call"]
        assert len(tool_call_events) == 1
        assert tool_call_events[0]["activity_text"] == "Fetching quote for AAPL"

    @pytest.mark.asyncio
    async def test_missing_template_gives_none(self):
        """Tools without activity_template should have activity_text: None."""
        from app.lib.agent.harness import InvestmentAgent

        async def mock_handler(input: dict, ctx: ToolContext) -> ToolResult:
            return ToolResult(output={"ok": True})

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
        registry.register(
            Tool(
                name="get_quote",
                description="",
                input_schema={"type": "object", "properties": {}},
                classification=ToolClassification.READ,
                handler=mock_handler,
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
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quote"}]
            ):
                events.append(event)

        tool_call_events = [e for e in events if e["type"] == "tool_call"]
        assert tool_call_events[0].get("activity_text") is None


class TestToolResultRenderHint:
    """A composite tool's per-operation render hint must reach the tool_result
    event — the harness resolves dynamic_render_hint with the tool_input so
    quote_card/chart/table survive the fold under one tool (#220)."""

    @pytest.mark.asyncio
    async def test_tool_result_carries_per_op_render_hint(self):
        from app.lib.agent.builtin_tools import Op, register_domain
        from app.lib.agent.harness import InvestmentAgent

        async def mock_handler(input: dict, ctx: ToolContext) -> ToolResult:
            return ToolResult(output={"ok": True})

        call_count = 0

        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                tc = MagicMock()
                tc.index = 0
                tc.id = "c0"
                tc.function = MagicMock()
                tc.function.name = "demo"
                tc.function.arguments = json.dumps({"operation": "charted"})

                async def _gen():
                    yield _make_chunk(tool_calls=[tc])
                    yield _make_chunk(finish_reason="tool_calls")

                return _gen()

            async def _gen():
                yield _make_chunk(content="Done")
                yield _make_chunk(finish_reason="stop")

            return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        register_domain(
            registry,
            name="demo",
            description="demo",
            params={},
            operations={
                "charted": Op(
                    mock_handler, ToolClassification.READ, render_hint="chart"
                ),
                "plain": Op(mock_handler, ToolClassification.READ),
            },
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
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "go"}]
            ):
                events.append(event)

        results = [e for e in events if e["type"] == "tool_result"]
        assert len(results) == 1
        assert results[0]["render_hint"] == "chart"
