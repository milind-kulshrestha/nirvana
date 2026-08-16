"""Tests for typed validation of memory-extraction LLM output (#236).

Memory extraction has two non-streamed LiteLLM paths (long-term facts in
``harness.extract_memory_facts`` and session summary in
``session_memory.extract_session_summary``). Both must reject empty choices,
missing/non-string content, non-success finish reasons, wrong top-level JSON
types, invalid enums, empty content, and unreasonable sizes/counts -- while
distinguishing an intentional schema-valid empty result (``no-facts``) from a
real extraction failure (``incomplete`` / ``malformed`` / ``schema-invalid`` /
``provider-error``).

These tests exercise the pure validators in ``app.lib.agent.memory_extraction``
plus the structured-telemetry hook on ``TurnLogger``. The validators never log
sensitive memory content.
"""

import json
from unittest.mock import MagicMock

from app.lib.agent.memory_extraction import (
    MemoryExtractionOutcome,
    MemoryExtractionKind,
    MemoryExtractionResult,
    validate_long_term_facts,
    validate_session_summary,
)
from app.lib.agent.memory_schemas import (
    FactType,
    MAX_FACTS,
    MAX_FACT_CONTENT_LENGTH,
    MAX_KEY_FACTS,
    MAX_KEY_FACT_LENGTH,
    MAX_SUMMARY_LENGTH,
)


def _make_response(
    content,
    finish_reason="stop",
    *,
    prompt_tokens=10,
    completion_tokens=5,
    response_cost=0.0001,
    choices=None,
    usage=True,
):
    """Build a LiteLLM-shaped non-streamed ModelResponse mock."""
    resp = MagicMock()
    if choices is not None:
        resp.choices = choices
    else:
        choice = MagicMock()
        choice.message.content = content
        choice.finish_reason = finish_reason
        resp.choices = [choice]
    resp.usage = (
        MagicMock(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
        if usage
        else None
    )
    resp._hidden_params = {"response_cost": response_cost}
    return resp


class TestValidateLongTermFacts:
    def test_valid_output_returns_success(self):
        resp = _make_response(
            json.dumps(
                {
                    "facts": [
                        {"fact_type": "preference", "content": "Prefers tech stocks"}
                    ]
                }
            )
        )
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.SUCCESS
        assert r.kind == MemoryExtractionKind.LONG_TERM_FACTS
        assert len(r.facts) == 1
        assert r.facts[0].fact_type == FactType.PREFERENCE
        assert r.facts[0].content == "Prefers tech stocks"
        assert r.usage is not None
        assert r.usage["input_tokens"] == 10
        assert r.usage["output_tokens"] == 5
        assert r.usage["cost_usd"] == 0.0001

    def test_valid_empty_facts_returns_no_facts(self):
        """An intentional schema-valid empty facts array is NOT a failure."""
        resp = _make_response(json.dumps({"facts": []}))
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.NO_FACTS
        assert r.facts == []
        assert r.usage is not None

    def test_bare_empty_object_returns_no_facts(self):
        """``{}`` (no ``facts`` key) is also a valid empty result."""
        resp = _make_response("{}")
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.NO_FACTS

    def test_empty_choices_returns_provider_error(self):
        resp = _make_response(None, choices=[])
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.PROVIDER_ERROR

    def test_content_none_returns_malformed(self):
        resp = _make_response(None)  # finish=stop, content None
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_finish_length_returns_incomplete(self):
        resp = _make_response('partial {"facts"', finish_reason="length")
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.INCOMPLETE

    def test_fenced_json_is_parsed(self):
        resp = _make_response(
            '```json\n{"facts": [{"fact_type": "preference", "content": "x"}]}\n```'
        )
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.SUCCESS
        assert r.facts[0].content == "x"

    def test_malformed_json_returns_malformed(self):
        resp = _make_response("not json at all")
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_scalar_top_level_returns_malformed(self):
        resp = _make_response("42")
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_list_top_level_returns_malformed(self):
        """A bare array (the old accepted shape) is now rejected."""
        resp = _make_response(json.dumps([{"fact_type": "preference", "content": "x"}]))
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_invalid_fact_type_returns_schema_invalid(self):
        resp = _make_response(
            json.dumps({"facts": [{"fact_type": "bogus", "content": "x"}]})
        )
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_empty_content_returns_schema_invalid(self):
        resp = _make_response(
            json.dumps({"facts": [{"fact_type": "preference", "content": ""}]})
        )
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_oversize_count_returns_schema_invalid(self):
        facts = [{"fact_type": "preference", "content": "x"}] * (MAX_FACTS + 1)
        resp = _make_response(json.dumps({"facts": facts}))
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_oversize_length_returns_schema_invalid(self):
        resp = _make_response(
            json.dumps(
                {
                    "facts": [
                        {
                            "fact_type": "preference",
                            "content": "x" * (MAX_FACT_CONTENT_LENGTH + 1),
                        }
                    ]
                }
            )
        )
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_reason_never_contains_memory_content(self):
        """Telemetry reason must not leak sensitive fact content."""
        secret = "TOPSECRET" * 10
        resp = _make_response(
            json.dumps({"facts": [{"fact_type": "bogus", "content": secret}]})
        )
        r = validate_long_term_facts(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID
        assert r.reason is not None
        assert "TOPSECRET" not in r.reason


class TestValidateSessionSummary:
    def test_valid_summary_returns_success(self):
        resp = _make_response(
            json.dumps({"summary": "User asked about AAPL", "key_facts": ["bullish"]})
        )
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SUCCESS
        assert r.kind == MemoryExtractionKind.SESSION_SUMMARY
        assert r.summary is not None
        assert r.summary.summary == "User asked about AAPL"
        assert r.summary.key_facts == ["bullish"]
        assert r.usage is not None

    def test_empty_object_returns_no_facts(self):
        """The prompt's intentional empty marker ``{}`` is not a failure."""
        resp = _make_response("{}")
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.NO_FACTS
        assert r.summary is None

    def test_summary_empty_string_returns_schema_invalid(self):
        resp = _make_response(json.dumps({"summary": "", "key_facts": []}))
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_key_facts_empty_string_returns_schema_invalid(self):
        resp = _make_response(json.dumps({"summary": "ok", "key_facts": [""]}))
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_oversize_summary_returns_schema_invalid(self):
        resp = _make_response(
            json.dumps({"summary": "x" * (MAX_SUMMARY_LENGTH + 1), "key_facts": []})
        )
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_oversize_key_facts_count_returns_schema_invalid(self):
        resp = _make_response(
            json.dumps({"summary": "ok", "key_facts": ["x"] * (MAX_KEY_FACTS + 1)})
        )
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_oversize_key_fact_length_returns_schema_invalid(self):
        resp = _make_response(
            json.dumps(
                {"summary": "ok", "key_facts": ["x" * (MAX_KEY_FACT_LENGTH + 1)]}
            )
        )
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID

    def test_list_top_level_returns_malformed(self):
        resp = _make_response(json.dumps(["x"]))
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_scalar_top_level_returns_malformed(self):
        resp = _make_response("42")
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_finish_length_returns_incomplete(self):
        resp = _make_response('{"summary":"par', finish_reason="length")
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.INCOMPLETE

    def test_empty_choices_returns_provider_error(self):
        resp = _make_response(None, choices=[])
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.PROVIDER_ERROR

    def test_content_none_returns_malformed(self):
        resp = _make_response(None)
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_malformed_json_returns_malformed(self):
        resp = _make_response("not json")
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.MALFORMED

    def test_fenced_json_parsed(self):
        resp = _make_response('```json\n{"summary": "ok", "key_facts": []}\n```')
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SUCCESS
        assert r.summary.summary == "ok"

    def test_reason_never_contains_memory_content(self):
        secret = "TOPSECRET" * 10
        # summary too long -> schema-invalid, reason must not echo the summary
        resp = _make_response(
            json.dumps(
                {"summary": "x" * (MAX_SUMMARY_LENGTH + 1), "key_facts": [secret]}
            )
        )
        r = validate_session_summary(resp)
        assert r.outcome == MemoryExtractionOutcome.SCHEMA_INVALID
        assert r.reason is not None
        assert "TOPSECRET" not in r.reason


class TestMemoryExtractionResult:
    def test_success_is_not_failure(self):
        r = MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.SUCCESS,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
        )
        assert r.is_success is True
        assert r.is_failure is False

    def test_no_facts_is_not_failure(self):
        r = MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.NO_FACTS,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
        )
        assert r.is_success is False
        assert r.is_failure is False  # intentional empty, not a failure

    def test_malformed_is_failure(self):
        r = MemoryExtractionResult(
            outcome=MemoryExtractionOutcome.MALFORMED,
            kind=MemoryExtractionKind.LONG_TERM_FACTS,
        )
        assert r.is_failure is True


class TestTurnLoggerMemoryExtraction:
    def test_logs_typed_event_without_sensitive_content(self, tmp_path, monkeypatch):
        monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
        from app.lib.agent.turn_logger import TurnLogger, read_log

        tl = TurnLogger(123)
        tl.log_memory_extraction(
            "long_term_facts",
            MemoryExtractionOutcome.SUCCESS.value,
            input_tokens=10,
            output_tokens=5,
            cost_usd=0.001,
            duration_ms=12,
            reason=None,
        )
        entries = read_log(123, log_dir=tmp_path)
        mem = [e for e in entries if e.get("event") == "memory_extraction"]
        assert len(mem) == 1
        e = mem[0]
        assert e["kind"] == "long_term_facts"
        assert e["outcome"] == "success"
        assert e["in_tok"] == 10
        assert e["out_tok"] == 5
        assert e["cost"] == 0.001
        assert e["dur_ms"] == 12
        # No sensitive memory content is ever logged.
        assert "facts" not in e
        assert "content" not in e
        assert "summary" not in e
        assert "key_facts" not in e

    def test_logs_failure_outcome_with_reason(self, tmp_path, monkeypatch):
        monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
        from app.lib.agent.turn_logger import TurnLogger, read_log

        tl = TurnLogger(456)
        tl.log_memory_extraction(
            "session_summary",
            MemoryExtractionOutcome.MALFORMED.value,
            input_tokens=8,
            output_tokens=0,
            cost_usd=None,
            duration_ms=3,
            reason="invalid_json",
        )
        entries = read_log(456, log_dir=tmp_path)
        e = next(e for e in entries if e.get("event") == "memory_extraction")
        assert e["outcome"] == "malformed"
        assert e["reason"] == "invalid_json"
        assert e["cost"] is None
