"""Wave 2 regression tests: TTFT timeout, OpenRouter usage.cost, prompt caching,
httpx/openai classification, cache_creation_tokens, claims_verifier naive dates,
and resume_after_action finalization."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import litellm
import pytest

from app.lib.agent.claims_verifier import _is_stale
from app.lib.agent.llm_retry import (
    FailureClass,
    classify_failure,
    stream_chunks_with_timeouts,
    user_message,
)
from app.lib.agent.numeric_claims import NumericClaim
from app.lib.agent.tool_adapter import anthropic_tools_to_openai, convert_messages_to_openai
from app.lib.agent.turn_logger import TurnLogger, _cache_tokens, list_logged_conversations
from app.lib.agent.usage_insights import _pricing_for


def test_classify_failure_maps_httpx_and_content_policy_correctly():
    assert classify_failure(httpx.ReadTimeout("slow")) is FailureClass.TIMEOUT
    assert classify_failure(httpx.ConnectError("down")) is FailureClass.CONNECTION
    assert (
        classify_failure(
            litellm.ContentPolicyViolationError("blocked", "m", "p")
        )
        is FailureClass.MALFORMED
    )


def test_user_message_handles_connection_and_prefixless_openai():
    msg, action = user_message(FailureClass.CONNECTION, None, "gpt-4o")
    assert "Couldn't reach OpenAI" in msg
    assert action is None
    msg2, action2 = user_message(
        FailureClass.AUTH_CONFIG, SimpleNamespace(status_code=401), "gpt-4o"
    )
    assert "OpenAI API key" in msg2
    assert "the model provider" not in msg2
    assert action2 == "settings"


@pytest.mark.asyncio
async def test_stream_first_chunk_uses_idle_timeout_not_short_connect_timeout(monkeypatch):
    monkeypatch.setenv("LLM_CONNECTION_TIMEOUT_SECONDS", "0.02")
    monkeypatch.setenv("LLM_STREAM_IDLE_TIMEOUT_SECONDS", "0.5")
    monkeypatch.setenv("LLM_OVERALL_TIMEOUT_SECONDS", "1.0")

    async def fast_connect_slow_ttft(**kwargs):
        async def _gen():
            await asyncio.sleep(0.06)  # > connect (0.02s), < idle (0.5s)
            yield {"chunk": 1}

        return _gen()

    chunks = [c async for c in stream_chunks_with_timeouts(fast_connect_slow_ttft, {})]
    assert chunks == [{"chunk": 1}]


def test_anthropic_prompt_caching_blocks_and_tool_marker():
    msgs = convert_messages_to_openai(
        [{"role": "user", "content": "hi"}],
        system_parts=[("system", "sys"), ("persona", "pers"), ("session", "sess")],
        cache_anthropic=True,
    )
    assert msgs[0]["role"] == "system"
    blocks = msgs[0]["content"]
    assert isinstance(blocks, list) and len(blocks) == 2
    assert blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert "sys" in blocks[0]["text"] and "pers" in blocks[0]["text"]
    assert "cache_control" not in blocks[1]
    assert blocks[1]["text"] == "sess"

    tools = anthropic_tools_to_openai(
        [{"name": "t1", "description": "d1", "input_schema": {}}, {"name": "t2", "description": "d2", "input_schema": {}}],
        cache_anthropic=True,
    )
    assert "cache_control" not in tools[0]
    assert tools[-1]["cache_control"] == {"type": "ephemeral"}


def test_cache_tokens_reads_cache_creation_tokens():
    usage = SimpleNamespace(
        prompt_tokens_details=SimpleNamespace(
            cached_tokens=1200, cache_creation_tokens=4500
        )
    )
    assert _cache_tokens(usage) == (1200, 4500)


def test_claims_verifier_is_stale_handles_naive_iso_date():
    claim = NumericClaim(raw="100", value=100.0, unit="usd", source="stocks", as_of="2026-04-01")
    now = datetime(2026, 4, 2, tzinfo=timezone.utc)
    assert _is_stale(claim, {"meta": {"ttl_seconds": 3600}}, now=now) is True
    assert _is_stale(claim, {"meta": {"expires_at": "2026-04-03"}}, now=now) is False


def test_turn_logger_preserves_zero_cost_and_counts_interrupted_tokens(tmp_path, monkeypatch):
    monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))
    tl = TurnLogger(701, detailed=False, log_dir=tmp_path)
    tl.log_turn_start("q", "m")
    tl.log_llm_call(1, 500, 50, 0.0, 100, "stop")
    tl.log_context_event("llm_attempt", attempt=1, outcome="failed", status_code=402)
    # Intentionally omit log_turn_end (simulate crash/interruption)

    rows = list_logged_conversations()
    row = next(r for r in rows if r["conversation_id"] == 701)
    assert row["total_cost"] == 0.0
    assert row["total_input_tokens"] == 500
    assert row["total_output_tokens"] == 50


def test_usage_insights_pricing_falls_back_for_openrouter_prefix():
    info = _pricing_for("openrouter/openai/gpt-4o-mini")
    assert info["pricing_known"] is True
    assert info["input_cost_per_token"] is not None
    assert info["output_cost_per_token"] is not None


@pytest.mark.asyncio
async def test_resume_after_action_handles_failure_without_masking_done(monkeypatch):
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    svc = ChatService(db=MagicMock(), user_id=1)
    action = SimpleNamespace(
        id=9,
        user_id=1,
        conversation_id=5,
        action_type="watchlist",
        action_payload={"tool_input": {}},
        status="pending",
    )
    svc.db.query.return_value.filter.return_value.first.return_value = action
    conv = SimpleNamespace(id=5)
    svc.get_or_create_conversation = MagicMock(return_value=conv)
    svc.get_conversation_messages = MagicMock(return_value=[{"role": "user", "content": "add"}])
    svc.save_assistant_message = MagicMock()

    class _FakeExec:
        def __init__(self, db, uid):
            pass

        async def execute(self, aid):
            return {"result": '{"ok": true}'}

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {"type": "token", "content": "Halfway..."}
            yield {"type": "tool_call", "tool": "stocks", "input": {}, "tool_use_id": "t1"}
            yield {"type": "error", "message": "provider down"}

    monkeypatch.setattr("app.services.action_executor.ActionExecutor", _FakeExec)
    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)

    events = [e async for e in svc.resume_after_action(9)]
    types = [e["type"] for e in events]
    assert "done" not in types
    assert "error" in types
    svc.save_assistant_message.assert_called_once()
    meta = svc.save_assistant_message.call_args.kwargs["metadata"]
    assert meta["status"] == "incomplete"
    assert meta["reason"] == "provider down"
    assert meta["tool_calls"][0]["tool"] == "stocks"
