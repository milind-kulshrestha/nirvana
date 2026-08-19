"""Tests for session memory extractor (F-M4) — typed contract (#236)."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.memory_extraction import MemoryExtractionOutcome
from app.lib.agent.session_memory import extract_session_summary, update_session_memory


def _mock_response(content, finish_reason="stop"):
    resp = MagicMock()
    resp.choices = [MagicMock()]
    resp.choices[0].message.content = content
    resp.choices[0].finish_reason = finish_reason
    resp.usage = MagicMock(prompt_tokens=10, completion_tokens=5)
    resp._hidden_params = {"response_cost": 0.0001}
    return resp


class TestExtractSessionSummary:
    @pytest.mark.asyncio
    async def test_valid_summary_returns_success(self):
        """A schema-valid summary is a success with the summary populated."""
        mock_response = _mock_response(
            json.dumps(
                {
                    "summary": "User researched AAPL earnings and compared to MSFT",
                    "key_facts": ["AAPL PE ratio is 28", "User prefers tech stocks"],
                }
            )
        )

        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=mock_response,
        ) as completion:
            result = await extract_session_summary(
                tool_results="get_quote(AAPL) -> price: 180\nget_quote(MSFT) -> price: 420",
                query="Compare AAPL and MSFT earnings",
                api_key="k",
            )

        # #235: session-memory keeps its purpose-specific 300-token cap.
        assert completion.await_args.kwargs["max_tokens"] == 300
        # #236: extraction returns a typed result, not a raw dict.
        assert result.outcome is MemoryExtractionOutcome.SUCCESS
        assert result.summary is not None
        assert result.summary.summary.startswith("User researched AAPL")
        assert "AAPL PE ratio is 28" in result.summary.key_facts

    @pytest.mark.asyncio
    async def test_empty_object_returns_no_facts(self):
        """``{}`` is an intentional empty result, not a failure."""
        mock_response = _mock_response("{}")
        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=mock_response,
        ):
            result = await extract_session_summary(
                tool_results="data", query="q", api_key="k"
            )
        assert result.outcome is MemoryExtractionOutcome.NO_FACTS
        assert result.summary is None

    @pytest.mark.asyncio
    async def test_provider_exception_returns_provider_error_and_is_non_fatal(self):
        """A provider exception is provider-error and must not raise."""
        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            side_effect=Exception("API down"),
        ):
            result = await extract_session_summary(
                tool_results="some data", query="test query", api_key="k"
            )
        assert result.outcome is MemoryExtractionOutcome.PROVIDER_ERROR
        assert result.is_failure

    @pytest.mark.asyncio
    async def test_invalid_json_returns_malformed(self):
        mock_response = _mock_response("not json at all")
        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=mock_response,
        ):
            result = await extract_session_summary(
                tool_results="data", query="q", api_key="k"
            )
        assert result.outcome is MemoryExtractionOutcome.MALFORMED

    @pytest.mark.asyncio
    async def test_truncated_response_returns_incomplete(self):
        mock_response = _mock_response('{"summary":"par', finish_reason="length")
        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=mock_response,
        ):
            result = await extract_session_summary(
                tool_results="data", query="q", api_key="k"
            )
        assert result.outcome is MemoryExtractionOutcome.INCOMPLETE

    @pytest.mark.asyncio
    async def test_records_typed_telemetry_without_content(self, tmp_path, monkeypatch):
        monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
        from app.lib.agent.turn_logger import TurnLogger, read_log

        tl = TurnLogger(777)
        mock_response = _mock_response(json.dumps({"summary": "ok", "key_facts": []}))
        with patch(
            "app.lib.agent.session_memory.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=mock_response,
        ):
            await extract_session_summary(
                tool_results="data", query="q", api_key="k", turn_log=tl
            )
        entries = read_log(777, log_dir=tmp_path)
        mem = [e for e in entries if e.get("event") == "memory_extraction"]
        assert len(mem) == 1
        e = mem[0]
        assert e["kind"] == "session_summary"
        assert e["outcome"] == "success"
        assert e["in_tok"] == 10
        assert e["out_tok"] == 5
        # No memory content in telemetry.
        assert "summary" not in e
        assert "key_facts" not in e

    @pytest.mark.asyncio
    async def test_no_api_key_returns_provider_error(self, monkeypatch):
        """Missing API key (config not set) is a non-fatal provider-error."""
        from app.config import settings

        monkeypatch.setattr(
            type(settings), "ANTHROPIC_API_KEY", property(lambda self: "")
        )
        result = await extract_session_summary(
            tool_results="data", query="q", api_key=None
        )
        assert result.outcome is MemoryExtractionOutcome.PROVIDER_ERROR
        assert result.reason == "no_api_key"

    @pytest.mark.asyncio
    async def test_no_api_key_records_provider_error_telemetry(
        self, monkeypatch, tmp_path
    ):
        """The no_api_key provider-error outcome is telemetered like every
        other outcome — it must not return before recording the event (#251)."""
        from app.config import settings

        monkeypatch.setattr(
            type(settings), "ANTHROPIC_API_KEY", property(lambda self: "")
        )
        monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
        from app.lib.agent.turn_logger import TurnLogger, read_log

        tl = TurnLogger(1251)
        await extract_session_summary(
            tool_results="data", query="q", api_key=None, turn_log=tl
        )

        entries = read_log(1251, log_dir=tmp_path)
        mem = [e for e in entries if e.get("event") == "memory_extraction"]
        assert len(mem) == 1
        e = mem[0]
        assert e["kind"] == "session_summary"
        assert e["outcome"] == "provider-error"
        assert e["reason"] == "no_api_key"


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
    mock_response = _mock_response(json.dumps({"summary": "summary", "key_facts": []}))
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

    assert result.outcome is MemoryExtractionOutcome.SUCCESS
    assert result.summary is not None
    assert result.summary.summary == "summary"
    assert captured_kwargs["timeout"] == 9.0
    assert captured_kwargs["num_retries"] == 0
