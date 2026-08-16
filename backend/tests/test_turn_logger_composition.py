"""Regression tests for issue #257 — provider-boundary context composition.

Two acceptance conditions, both written RED first:

1. Every ``llm_call`` entry carries a composition breakdown (system prefix,
   tool schemas, prior messages, scratchpad/tool results, skills/memory/session)
   whose parts approximately sum to the reported input tokens.
2. Cache metrics (cache-read / cache-write) are recorded when the provider
   reports them via the LiteLLM usage object.

This is log-only telemetry — no behavior change to the harness loop. The
composition is computed by the harness from the EXACT provider-bound payload
and recorded by ``TurnLogger.log_llm_call``; cache fields are extracted by the
logger from the LiteLLM ``usage`` object (single point of cache-field
knowledge).
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Direct logger API — cache metrics recorded when the provider reports them
# ---------------------------------------------------------------------------


class _Usage:
    """Minimal stand-in for a LiteLLM Usage object with cache details.

    Avoids MagicMock auto-attributes so the logger's ``getattr`` extraction
    sees real ints (or real None), not truthy mocks.
    """

    def __init__(
        self,
        prompt_tokens,
        completion_tokens,
        cached_tokens=None,
        cache_write_tokens=None,
        with_details=True,
    ):
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens

        class _Details:
            pass

        d = _Details()
        d.cached_tokens = cached_tokens
        d.cache_write_tokens = cache_write_tokens
        # When the provider reports no cache info at all, ``prompt_tokens_details``
        # is absent (None) — mirroring providers that never populate it.
        self.prompt_tokens_details = d if with_details else None


def test_llm_call_records_cache_metrics_when_provider_reports_them():
    """Cache-read / cache-write tokens are persisted when the usage object
    carries them (Anthropic prompt caching, OpenAI cached tokens)."""
    with tempfile.TemporaryDirectory() as tmp:
        from app.lib.agent.turn_logger import TurnLogger

        log = TurnLogger(conversation_id=101, detailed=True, log_dir=Path(tmp))
        log.log_llm_call(
            iteration=1,
            input_tokens=500,
            output_tokens=20,
            cost_usd=0.01,
            duration_ms=5,
            finish_reason="stop",
            usage=_Usage(
                prompt_tokens=500,
                completion_tokens=20,
                cached_tokens=420,
                cache_write_tokens=30,
            ),
        )
        entry = json.loads((Path(tmp) / "101.jsonl").read_text().strip())
        assert entry["event"] == "llm_call"
        assert entry["cache_read_tokens"] == 420
        assert entry["cache_write_tokens"] == 30


def test_llm_call_omits_cache_metrics_when_provider_reports_none():
    """When the provider returns no cache details, no cache values are
    fabricated — the keys are absent (not silent measured-zero)."""
    with tempfile.TemporaryDirectory() as tmp:
        from app.lib.agent.turn_logger import TurnLogger

        log = TurnLogger(conversation_id=102, detailed=True, log_dir=Path(tmp))
        log.log_llm_call(
            iteration=1,
            input_tokens=500,
            output_tokens=20,
            cost_usd=0.01,
            duration_ms=5,
            finish_reason="stop",
            usage=_Usage(500, 20, with_details=False),
        )
        entry = json.loads((Path(tmp) / "102.jsonl").read_text().strip())
        assert "cache_read_tokens" not in entry
        assert "cache_write_tokens" not in entry


def test_llm_call_without_usage_omits_cache_metrics():
    """A call with no usage object at all (e.g. interrupted) records no cache
    metrics — backward compatible with the pre-#257 signature."""
    with tempfile.TemporaryDirectory() as tmp:
        from app.lib.agent.turn_logger import TurnLogger

        log = TurnLogger(conversation_id=103, detailed=True, log_dir=Path(tmp))
        log.log_llm_call(
            iteration=1,
            input_tokens=10,
            output_tokens=5,
            cost_usd=None,
            duration_ms=5,
            finish_reason="stop",
        )
        entry = json.loads((Path(tmp) / "103.jsonl").read_text().strip())
        assert "cache_read_tokens" not in entry
        assert "cache_write_tokens" not in entry
        assert "composition" not in entry


# ---------------------------------------------------------------------------
# Harness-driven — composition breakdown present + self-consistent
# ---------------------------------------------------------------------------


def _chunk(*, content=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = None
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = None
    chunk._hidden_params = {"response_cost": None}
    return chunk


def _build_agent(db, conversation_id=None):
    """Build an InvestmentAgent without running __init__ (no DB / file reads).

    Mirrors test_turn_usage_cumulative.py. ``system_prompt_parts`` is set to a
    realistic layered breakdown so the harness composition logic exercises the
    stable-prefix / persona / session split exactly as ``__init__`` would.
    """
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.tool_protocol import ToolContext, Tool, ToolClassification, ToolResult
    from app.lib.agent.tool_registry import ToolRegistry

    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = conversation_id
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = (
        "You are Nirvana.\n\nPersona: macro strategist.\n\n"
        "Current date: January 01, 2026"
    )
    agent.system_prompt_parts = [
        ("system", "You are Nirvana."),
        ("persona", "Persona: macro strategist."),
        ("session", "Current date: January 01, 2026"),
    ]
    agent.config = DEFAULT_HARNESS_CONFIG
    agent.registry = ToolRegistry()

    async def handler(inp, ctx):
        return ToolResult(output={"price": 150})

    agent.registry.register(
        Tool(
            name="get_quote",
            description="Get a quote",
            input_schema={
                "type": "object",
                "properties": {"symbol": {"type": "string"}},
                "required": ["symbol"],
            },
            classification=ToolClassification.READ,
            handler=handler,
        )
    )
    agent.tool_context = ToolContext(db=db, user_id=1)
    return agent


def _mock_db():
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    return db


@pytest.mark.asyncio
async def test_composition_breakdown_present_and_self_consistent_on_real_turn(
    monkeypatch, tmp_path
):
    """A real harness turn records a per-call composition breakdown whose parts
    sum (approximately) to the reported input tokens (#257 AC).

    The mocked provider is FAITHFUL: it computes ``prompt_tokens`` from the
    exact kwargs it received using the same token estimator the harness uses
    for composition. Therefore the harness's composition sum equals the
    provider-reported ``in_tok`` — proving the breakdown accounts for the whole
    provider-bound payload, not just a slice.
    """
    monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))

    from app.lib.agent.harness import _estimate_payload_tokens

    async def fake_acompletion(**kwargs):
        pt = _estimate_payload_tokens(
            model=kwargs["model"],
            messages=kwargs["messages"],
            tools=kwargs.get("tools") or [],
        )

        async def _gen():
            yield _chunk(content="All set.")
            yield _chunk(finish_reason="stop")
            u = MagicMock(
                prompt_tokens=pt, completion_tokens=5
            )
            u.prompt_tokens_details = None
            final = MagicMock()
            final.choices = []
            final.usage = u
            final._hidden_params = {"response_cost": None}
            yield final

        return _gen()

    cid = 7777
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(_mock_db(), conversation_id=cid)
        events = [
            e
            async for e in agent.stream_response(
                [
                    {"role": "user", "content": "what is the market doing today"},
                    {"role": "assistant", "content": "tell me more"},
                    {"role": "user", "content": "quote AAPL please"},
                ]
            )
        ]

    # The turn completed.
    assert any(e["type"] == "done" for e in events)

    from app.lib.agent.turn_logger import read_log

    entries = read_log(cid, log_dir=tmp_path)
    llm_calls = [e for e in entries if e.get("event") == "llm_call"]
    assert llm_calls, "expected at least one llm_call entry"
    entry = llm_calls[0]

    # 1. Composition breakdown is present.
    assert "composition" in entry, "llm_call entry must carry a composition breakdown"
    comp = entry["composition"]
    assert isinstance(comp, dict) and comp, "composition must be a non-empty dict"

    # Required buckets for a context-efficiency baseline (#257).
    for key in ("system_prefix", "tool_schemas", "messages", "scratchpad"):
        assert key in comp, f"composition missing required bucket '{key}'"

    # 2. Every part is a non-negative integer (no NaN / mock leakage).
    for name, val in comp.items():
        assert isinstance(val, int) and val >= 0, (
            f"composition part '{name}' must be a non-negative int, got {val!r}"
        )

    # 3. Self-consistency: the parts approximately sum to reported input tokens.
    in_tok = entry["in_tok"]
    assert in_tok and in_tok > 0
    total = sum(comp.values())
    # The harness estimates the whole payload with the same tokenizer the
    # faithful provider uses, so the split sums exactly to in_tok (char-based
    # split of a single token count distributes the remainder back). Allow a
    # tiny int-rounding slack.
    assert total == in_tok, (
        f"composition parts sum to {total} but in_tok={in_tok} "
        f"(parts={comp})"
    )
