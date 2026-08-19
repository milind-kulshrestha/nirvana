"""Integration tests for ``harness.extract_memory_facts`` — the long-term-fact
extraction path (#236).

Covers the wrapper around the validator: typed outcome, non-fatal provider
errors, no-partial-writes semantics (only ``success`` carries facts), and
structured telemetry with usage/cost and no sensitive content.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.lib.agent.memory_extraction import MemoryExtractionOutcome
from app.lib.agent.memory_schemas import FactType


def _mock_response(content, finish_reason="stop"):
    resp = MagicMock()
    resp.choices = [MagicMock()]
    resp.choices[0].message.content = content
    resp.choices[0].finish_reason = finish_reason
    resp.usage = MagicMock(prompt_tokens=12, completion_tokens=7)
    resp._hidden_params = {"response_cost": 0.0002}
    return resp


def _set_api_key(monkeypatch, value):
    from app.config import settings

    monkeypatch.setattr(
        type(settings), "ANTHROPIC_API_KEY", property(lambda self: value)
    )


class TestExtractMemoryFacts:
    @pytest.mark.asyncio
    async def test_valid_facts_return_success(self, monkeypatch):
        _set_api_key(monkeypatch, "k")
        from app.lib.agent.harness import extract_memory_facts

        resp = _mock_response(
            json.dumps(
                {"facts": [{"fact_type": "preference", "content": "Prefers AAPL"}]}
            )
        )
        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=resp,
        ):
            result = await extract_memory_facts("User: hi", 1)

        assert result.outcome is MemoryExtractionOutcome.SUCCESS
        assert len(result.facts) == 1
        assert result.facts[0].fact_type is FactType.PREFERENCE
        assert result.facts[0].content == "Prefers AAPL"
        assert result.usage["cost_usd"] == 0.0002

    @pytest.mark.asyncio
    async def test_valid_empty_facts_return_no_facts(self, monkeypatch):
        _set_api_key(monkeypatch, "k")
        from app.lib.agent.harness import extract_memory_facts

        resp = _mock_response(json.dumps({"facts": []}))
        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=resp,
        ):
            result = await extract_memory_facts("User: hi", 1)

        assert result.outcome is MemoryExtractionOutcome.NO_FACTS
        assert result.facts == []

    @pytest.mark.asyncio
    async def test_invalid_fact_type_returns_schema_invalid(self, monkeypatch):
        _set_api_key(monkeypatch, "k")
        from app.lib.agent.harness import extract_memory_facts

        resp = _mock_response(
            json.dumps({"facts": [{"fact_type": "bogus", "content": "x"}]})
        )
        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=resp,
        ):
            result = await extract_memory_facts("User: hi", 1)

        assert result.outcome is MemoryExtractionOutcome.SCHEMA_INVALID
        assert result.facts == []  # no partial facts surfaced

    @pytest.mark.asyncio
    async def test_malformed_response_returns_malformed(self, monkeypatch):
        _set_api_key(monkeypatch, "k")
        from app.lib.agent.harness import extract_memory_facts

        resp = _mock_response("not json")
        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=resp,
        ):
            result = await extract_memory_facts("User: hi", 1)

        assert result.outcome is MemoryExtractionOutcome.MALFORMED

    @pytest.mark.asyncio
    async def test_truncated_returns_incomplete(self, monkeypatch):
        _set_api_key(monkeypatch, "k")
        from app.lib.agent.harness import extract_memory_facts

        resp = _mock_response('{"facts":', finish_reason="length")
        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=resp,
        ):
            result = await extract_memory_facts("User: hi", 1)

        assert result.outcome is MemoryExtractionOutcome.INCOMPLETE

    @pytest.mark.asyncio
    async def test_provider_exception_is_non_fatal(self, monkeypatch):
        """A LiteLLM exception must not raise out of the extractor."""
        _set_api_key(monkeypatch, "k")
        from app.lib.agent.harness import extract_memory_facts

        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            side_effect=Exception("boom"),
        ):
            result = await extract_memory_facts("User: hi", 1)

        assert result.outcome is MemoryExtractionOutcome.PROVIDER_ERROR
        assert result.is_failure
        assert result.facts == []

    @pytest.mark.asyncio
    async def test_no_api_key_returns_provider_error(self, monkeypatch):
        _set_api_key(monkeypatch, "")
        from app.lib.agent.harness import extract_memory_facts

        result = await extract_memory_facts("User: hi", 1)
        assert result.outcome is MemoryExtractionOutcome.PROVIDER_ERROR
        assert result.reason == "no_api_key"

    @pytest.mark.asyncio
    async def test_no_api_key_records_provider_error_telemetry(
        self, monkeypatch, tmp_path
    ):
        """The no_api_key provider-error outcome is telemetered like every
        other outcome — it must not return before recording the event (#251)."""
        _set_api_key(monkeypatch, "")
        monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
        from app.lib.agent.harness import extract_memory_facts
        from app.lib.agent.turn_logger import TurnLogger, read_log

        tl = TurnLogger(1251)
        await extract_memory_facts("User: hi", 1, turn_log=tl)

        entries = read_log(1251, log_dir=tmp_path)
        mem = [e for e in entries if e.get("event") == "memory_extraction"]
        assert len(mem) == 1
        e = mem[0]
        assert e["kind"] == "long_term_facts"
        assert e["outcome"] == "provider-error"
        assert e["reason"] == "no_api_key"

    @pytest.mark.asyncio
    async def test_records_telemetry_with_usage_and_no_content(
        self, monkeypatch, tmp_path
    ):
        _set_api_key(monkeypatch, "k")
        monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
        from app.lib.agent.harness import extract_memory_facts
        from app.lib.agent.turn_logger import TurnLogger, read_log

        tl = TurnLogger(999)
        resp = _mock_response(
            json.dumps(
                {"facts": [{"fact_type": "preference", "content": "secret-pref"}]}
            )
        )
        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=resp,
        ):
            await extract_memory_facts("User: hi", 1, turn_log=tl)

        entries = read_log(999, log_dir=tmp_path)
        mem = [e for e in entries if e.get("event") == "memory_extraction"]
        assert len(mem) == 1
        e = mem[0]
        assert e["kind"] == "long_term_facts"
        assert e["outcome"] == "success"
        assert e["in_tok"] == 12
        assert e["out_tok"] == 7
        assert e["cost"] == 0.0002
        # Sensitive content never reaches telemetry.
        assert "facts" not in e
        assert "content" not in e
        assert "secret-pref" not in json.dumps(e)

    @pytest.mark.asyncio
    async def test_attaches_telemetry_to_conversation_when_no_turn_log(
        self, monkeypatch, tmp_path
    ):
        """Without a turn_log, a conversation_id still attaches to turn telemetry."""
        _set_api_key(monkeypatch, "k")
        monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
        from app.lib.agent.harness import extract_memory_facts
        from app.lib.agent.turn_logger import read_log

        resp = _mock_response(json.dumps({"facts": []}))
        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            return_value=resp,
        ):
            await extract_memory_facts("User: hi", 1, conversation_id=321)

        entries = read_log(321, log_dir=tmp_path)
        mem = [e for e in entries if e.get("event") == "memory_extraction"]
        assert len(mem) == 1
        assert mem[0]["outcome"] == "no-facts"

    @pytest.mark.asyncio
    async def test_response_format_json_object_requested(self, monkeypatch):
        """The call opts into LiteLLM structured-output where available."""
        _set_api_key(monkeypatch, "k")
        from app.lib.agent.harness import extract_memory_facts

        captured = {}
        resp = _mock_response(json.dumps({"facts": []}))

        async def fake(**kwargs):
            captured.update(kwargs)
            return resp

        with patch(
            "app.lib.agent.harness.litellm.acompletion",
            new_callable=AsyncMock,
            side_effect=fake,
        ):
            await extract_memory_facts("User: hi", 1)

        assert captured.get("response_format") == {"type": "json_object"}
        assert captured.get("stream") is False
