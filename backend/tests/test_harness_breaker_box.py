"""Tests for BreakerBox integration in harness (F-M1)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry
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


class TestHarnessBreakerBox:
    @pytest.mark.asyncio
    async def test_tool_breaker_stops_after_consecutive_failures(self):
        """Tool failures should trip the 'tool' breaker and stop the loop."""
        from app.lib.agent.harness import InvestmentAgent

        async def failing_handler(input: dict, ctx: ToolContext) -> ToolResult:
            raise RuntimeError("always fails")

        call_count = 0
        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            tc = MagicMock()
            tc.index = 0
            tc.id = f"c{call_count}"
            tc.function = MagicMock()
            tc.function.name = "bad_tool"
            tc.function.arguments = "{}"
            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")
            return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="bad_tool", description="", input_schema={},
            classification=ToolClassification.READ, handler=failing_handler,
        ))
        registry.freeze()

        config = HarnessConfig(tool_breaker_max_consecutive=2, tool_breaker_max_total=5)

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "Test"
            agent.skill_manager = MagicMock()
            agent.config = config
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "run"}]):
                events.append(event)

        error_events = [e for e in events if e["type"] == "error"]
        assert any("tool failures" in e["message"].lower() for e in error_events)
        assert call_count <= 3
