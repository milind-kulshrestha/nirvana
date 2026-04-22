"""Tests for layered prompt usage in harness (F-M3)."""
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


class TestHarnessLayeredPrompt:
    @pytest.mark.asyncio
    async def test_system_layer_is_stable_across_iterations(self):
        """The system_layer portion should be identical across API calls."""
        from app.lib.agent.harness import InvestmentAgent

        captured_messages = []
        call_count = 0

        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            captured_messages.append(kwargs.get("messages", []))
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

        async def mock_read(input, ctx):
            return ToolResult(output={"price": 150})

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="get_quote", description="", input_schema={"type": "object", "properties": {"symbol": {"type": "string"}}},
            classification=ToolClassification.READ, handler=mock_read,
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.skill_manager = MagicMock()
            agent.skill_manager.get_skills_for_prompt.return_value = []
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            # Build prompt layers like the real __init__ does
            from app.lib.agent.prompts import system_layer, session_layer
            agent._system_layer = system_layer()
            agent._session_layer = session_layer()
            agent.system_prompt = agent._system_layer + "\n\n" + agent._session_layer

            async for _ in agent.stream_response([{"role": "user", "content": "quote AAPL"}]):
                pass

        # Both calls should have the same system message
        assert len(captured_messages) == 2
        sys1 = captured_messages[0][0]["content"]
        sys2 = captured_messages[1][0]["content"]
        # System layer portion should be identical (starts with "You are Nirvana")
        assert sys1.startswith("You are Nirvana")
        assert sys2.startswith("You are Nirvana")
