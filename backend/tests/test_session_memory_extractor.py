"""Tests for session memory extractor (F-M4)."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.session_memory import extract_session_summary, update_session_memory


class TestExtractSessionSummary:
    @pytest.mark.asyncio
    async def test_returns_summary_dict(self):
        """Extractor should return a dict with summary and key_facts."""
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = json.dumps(
            {
                "summary": "User researched AAPL earnings and compared to MSFT",
                "key_facts": ["AAPL PE ratio is 28", "User prefers tech stocks"],
            }
        )

        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=mock_response,
        ):
            result = await extract_session_summary(
                tool_results="get_quote(AAPL) -> price: 180\nget_quote(MSFT) -> price: 420",
                query="Compare AAPL and MSFT earnings",
            )

        assert "summary" in result
        assert "key_facts" in result
        assert isinstance(result["key_facts"], list)

    @pytest.mark.asyncio
    async def test_returns_empty_on_failure(self):
        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            side_effect=Exception("API down"),
        ):
            result = await extract_session_summary(
                tool_results="some data",
                query="test query",
            )
        assert result == {}

    @pytest.mark.asyncio
    async def test_returns_empty_on_invalid_json(self):
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = "not json at all"

        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=mock_response,
        ):
            result = await extract_session_summary(tool_results="data", query="q")
        assert result == {}


class TestUpdateSessionMemory:
    def test_stores_summary_on_conversation(self):
        db = MagicMock()
        conv = MagicMock()
        conv.session_memory = None
        db.query.return_value.filter.return_value.first.return_value = conv

        update_session_memory(
            db,
            conversation_id=1,
            summary={"summary": "User asked about AAPL", "key_facts": ["bullish"]},
        )

        assert conv.session_memory is not None
        assert conv.session_memory["summary"] == "User asked about AAPL"
        db.commit.assert_called_once()

    def test_merges_with_existing(self):
        db = MagicMock()
        conv = MagicMock()
        conv.session_memory = {
            "summary": "Old summary",
            "key_facts": ["fact1"],
        }
        db.query.return_value.filter.return_value.first.return_value = conv

        update_session_memory(
            db,
            conversation_id=1,
            summary={"summary": "New summary", "key_facts": ["fact2"]},
        )

        assert conv.session_memory["summary"] == "New summary"
        # Should keep old facts and add new ones
        assert "fact1" in conv.session_memory["key_facts"]
        assert "fact2" in conv.session_memory["key_facts"]

    def test_noop_when_no_conversation(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        # Should not raise
        update_session_memory(db, conversation_id=999, summary={"summary": "x"})
        db.commit.assert_not_called()


@pytest.mark.asyncio
async def test_session_summary_applies_timeout_and_disables_litellm_retries(
    monkeypatch,
):
    monkeypatch.setenv("LLM_OVERALL_TIMEOUT_SECONDS", "9")
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = json.dumps(
        {"summary": "summary", "key_facts": []}
    )
    captured_kwargs = {}

    async def fake_acompletion(**kwargs):
        captured_kwargs.update(kwargs)
        return mock_response

    with patch(
        "app.lib.agent.session_memory.litellm.acompletion",
        side_effect=fake_acompletion,
    ):
        result = await extract_session_summary(
            tool_results="data", query="q", api_key="test-key"
        )

    assert result["summary"] == "summary"
    assert captured_kwargs["timeout"] == 9.0
    assert captured_kwargs["num_retries"] == 0
