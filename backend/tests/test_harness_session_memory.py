"""Tests for session memory extraction in harness end-of-turn (F-M4)."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.memory_extraction import (
    MemoryExtractionKind,
    MemoryExtractionOutcome,
    MemoryExtractionResult,
)
from app.lib.agent.memory_schemas import SessionSummaryExtraction
from app.lib.agent.tool_protocol import ToolContext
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


class TestHarnessSessionMemory:
    @pytest.mark.asyncio
    async def test_extract_called_on_done_when_enabled(self):
        """When session_memory_enabled and conversation_id set, extraction should fire."""
        from app.lib.agent.harness import InvestmentAgent

        async def fake_acompletion(**kwargs):
            async def _gen():
                yield _make_chunk(content="Hello")
                yield _make_chunk(finish_reason="stop")

            return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        config = HarnessConfig(session_memory_enabled=True)

        with (
            patch(
                "app.lib.agent.harness.litellm.acompletion",
                side_effect=fake_acompletion,
            ),
            patch(
                "app.lib.agent.session_memory.extract_session_summary",
                new_callable=AsyncMock,
                return_value=MemoryExtractionResult(
                    outcome=MemoryExtractionOutcome.SUCCESS,
                    kind=MemoryExtractionKind.SESSION_SUMMARY,
                    summary=SessionSummaryExtraction(summary="test", key_facts=[]),
                ),
            ) as mock_extract,
            patch("app.lib.agent.session_memory.update_session_memory") as mock_update,
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 42
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.skill_manager = MagicMock()
            agent.config = config
            agent.registry = ToolRegistry()
            agent.registry.freeze()
            agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=42)

            from app.lib.agent.prompts import system_layer, session_layer

            agent._system_layer = system_layer()
            agent._session_layer = session_layer()
            agent.system_prompt = agent._system_layer + "\n\n" + agent._session_layer

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "hi"}]
            ):
                events.append(event)

        mock_extract.assert_called_once()
        mock_update.assert_called_once()

    @pytest.mark.asyncio
    async def test_extract_skipped_when_disabled(self):
        """When session_memory_enabled=False, no extraction."""
        from app.lib.agent.harness import InvestmentAgent

        async def fake_acompletion(**kwargs):
            async def _gen():
                yield _make_chunk(content="Hello")
                yield _make_chunk(finish_reason="stop")

            return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        config = HarnessConfig(session_memory_enabled=False)

        with (
            patch(
                "app.lib.agent.harness.litellm.acompletion",
                side_effect=fake_acompletion,
            ),
            patch(
                "app.lib.agent.session_memory.extract_session_summary",
                new_callable=AsyncMock,
            ) as mock_extract,
        ):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 42
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.skill_manager = MagicMock()
            agent.config = config
            agent.registry = ToolRegistry()
            agent.registry.freeze()
            agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=42)

            from app.lib.agent.prompts import system_layer, session_layer

            agent._system_layer = system_layer()
            agent._session_layer = session_layer()
            agent.system_prompt = agent._system_layer + "\n\n" + agent._session_layer

            async for _ in agent.stream_response([{"role": "user", "content": "hi"}]):
                pass

        mock_extract.assert_not_called()
