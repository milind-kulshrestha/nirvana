"""Cumulative turn-usage persistence across multi-call responses (#234).

A successful agent turn can make several LLM calls (tool-planning iterations
plus a final prose response). The terminal ``done`` event — and the assistant-
message metadata persisted from it — must carry CUMULATIVE input tokens, output
tokens and cost summed across every call in the user-visible turn, not just the
final call. Unknown telemetry (a call that streamed no usage chunk) must stay
unknown via an explicit completeness flag, never silently coerced to measured
zero.

These are distinct from:

* the per-call ``llm_call`` log entries (kept verbatim in the turn log) and the
  TurnLogger ``turn_end`` totals (aggregated per call for the Log Inspector);
* #15 (provider calls where usage is missing) and #233 (Log Inspector
  aggregation across incomplete turns).

Naming the distinction: the TurnLogger accumulates every completed call into a
JSONL ``turn_end`` summary for telemetry/audit; the harness accumulators below
feed the user-facing ``done.usage`` / assistant-message metadata. Both sum per
call, but the harness path preserves a ``complete`` flag instead of folding
unknown telemetry into 0.
"""

from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Stream-chunk helpers
#
# MagicMock auto-attributes are truthy, so every field the harness reads via
# truthiness (delta.content, delta.tool_calls, chunk.usage) is set to a real
# None when absent — otherwise the loop mis-classifies the chunk.
# ---------------------------------------------------------------------------


def _chunk(*, content=None, tool_calls=None, finish_reason=None):
    """A stream chunk with a single choice (content / tool_calls / finish)."""
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = None
    chunk._hidden_params = {"response_cost": None}
    return chunk


def _usage_chunk(prompt_tokens, completion_tokens, response_cost):
    """The final LiteLLM usage chunk: empty ``choices``, populated ``usage``."""
    chunk = MagicMock()
    chunk.choices = []  # harness captures usage then `continue`s
    chunk.usage = MagicMock(
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
    )
    chunk._hidden_params = {"response_cost": response_cost}
    return chunk


def _tool_call_delta(name, args_json, call_id, index=0):
    tc = MagicMock()
    tc.index = index
    tc.id = call_id
    tc.function = MagicMock()
    tc.function.name = name
    tc.function.arguments = args_json
    return tc


# ---------------------------------------------------------------------------
# Agent + tool fixtures
# ---------------------------------------------------------------------------


def _build_agent(db, conversation_id=None, session_memory=False):
    """Build an InvestmentAgent without running __init__ (no DB / file reads).

    Mirrors the pattern in test_harness_litellm.py so the harness loop is
    exercised against a mocked LiteLLM stream in isolation.
    """
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.tool_protocol import ToolContext
    from app.lib.agent.tool_registry import ToolRegistry

    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = conversation_id
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "You are helpful."
    agent.skill_manager = MagicMock()
    agent.skill_manager.get_skills_for_prompt.return_value = ""
    cfg = DEFAULT_HARNESS_CONFIG
    if not session_memory:
        cfg = replace(cfg, session_memory_enabled=False)
    agent.config = cfg
    agent.registry = ToolRegistry()
    agent.tool_context = ToolContext(db=db, user_id=1)
    return agent


def _register_get_quote(agent):
    """Register a no-op READ tool so tool-call iterations can complete."""
    from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult

    async def handler(input, ctx):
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
    return agent


def _mock_db():
    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None
    return db


# ---------------------------------------------------------------------------
# Acceptance: cumulative usage across tool iterations + final prose
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_done_usage_cumulative_across_tool_iterations():
    """The ``done`` event sums tokens + cost across EVERY LLM call in the turn.

    Two tool-planning iterations followed by a final prose response. The
    persisted usage must equal the sum of all three calls, not just the final
    one. Regression for #234: the harness previously reset ``usage`` /
    ``response_cost`` each iteration and emitted only the final call's totals.
    """
    call = {"n": 0}

    async def fake_acompletion(**kwargs):
        call["n"] += 1
        n = call["n"]

        async def _gen():
            if n == 1:  # tool-planning call 1
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"AAPL"}', "c1")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(100, 10, 0.0010)
            elif n == 2:  # tool-planning call 2
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"MSFT"}', "c2")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(120, 12, 0.0012)
            else:  # final prose response
                yield _chunk(content="All set.")
                yield _chunk(finish_reason="stop")
                yield _usage_chunk(200, 20, 0.0020)

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _register_get_quote(_build_agent(_mock_db()))
        events = [
            e
            async for e in agent.stream_response(
                [{"role": "user", "content": "quote AAPL and MSFT"}]
            )
        ]

    done = next(e for e in events if e["type"] == "done")
    # Sum across all three calls — not just the final prose call.
    assert done["usage"]["input_tokens"] == 100 + 120 + 200
    assert done["usage"]["output_tokens"] == 10 + 12 + 20
    assert done["usage"]["cost_usd"] == pytest.approx(0.0010 + 0.0012 + 0.0020)
    # Every call carried telemetry → fully accounted for.
    assert done["usage"]["complete"] is True


# ---------------------------------------------------------------------------
# Acceptance: unknown telemetry stays unknown (completeness flag)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_done_usage_flags_incomplete_when_one_call_lacks_telemetry():
    """A call that streams no usage chunk must not be silent measured-zero.

    Mixed telemetry: iteration 2 yields no usage chunk, so its token counts and
    cost are unknown. The cumulative ``done.usage`` must (a) flag the turn as
    incomplete, (b) report cost as unknown (None) rather than a misleading
    partial bill, and (c) keep token totals as a flagged partial sum of the
    calls that did report. Regression for #234's completeness AC.
    """
    call = {"n": 0}

    async def fake_acompletion(**kwargs):
        call["n"] += 1
        n = call["n"]

        async def _gen():
            if n == 1:  # tool call with telemetry
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"AAPL"}', "c1")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(100, 10, 0.0010)
            elif n == 2:  # tool call with NO usage chunk (unknown telemetry)
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"MSFT"}', "c2")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                # no usage chunk → usage stays None, cost unknown
            else:  # final prose with telemetry
                yield _chunk(content="All set.")
                yield _chunk(finish_reason="stop")
                yield _usage_chunk(200, 20, 0.0020)

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _register_get_quote(_build_agent(_mock_db()))
        events = [
            e
            async for e in agent.stream_response(
                [{"role": "user", "content": "quote AAPL and MSFT"}]
            )
        ]

    done = next(e for e in events if e["type"] == "done")
    # Completeness flag exposed — never silent measured-zero for the missing call.
    assert done["usage"]["complete"] is False
    # Cost is unknown (a partial bill would be misleading) — not 0.
    assert done["usage"]["cost_usd"] is None
    # Tokens are a flagged partial sum: calls 1 + 3 (call 2 contributed nothing
    # because its telemetry was missing, not because it used zero tokens).
    assert done["usage"]["input_tokens"] == 100 + 200
    assert done["usage"]["output_tokens"] == 10 + 20


# ---------------------------------------------------------------------------
# Acceptance: same semantics for confirm/resume turns
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resume_turn_usage_is_cumulative():
    """A resumed turn (after a confirmed action) accumulates usage the same way.

    The harness loop is shared between normal and resume turns —
    ``resume_context`` only primes the scratchpad. Cumulative semantics must
    therefore apply identically. Regression for #234's "normal + confirm/resume"
    AC.
    """
    call = {"n": 0}

    async def fake_acompletion(**kwargs):
        call["n"] += 1
        n = call["n"]

        async def _gen():
            if n == 1:  # resumed first call → tool plan
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"AAPL"}', "c1")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(80, 8, 0.0008)
            elif n == 2:  # second tool plan
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"MSFT"}', "c2")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(90, 9, 0.0009)
            else:  # final prose
                yield _chunk(content="Done after resume.")
                yield _chunk(finish_reason="stop")
                yield _usage_chunk(150, 15, 0.0015)

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _register_get_quote(_build_agent(_mock_db()))
        events = [
            e
            async for e in agent.stream_response(
                [{"role": "user", "content": "make a tech watchlist"}],
                resume_context={
                    "tool_name": "create_watchlist",
                    "tool_input": {"name": "Tech"},
                    "result": '{"id": 5, "name": "Tech", "status": "created"}',
                },
            )
        ]

    done = next(e for e in events if e["type"] == "done")
    assert done["usage"]["input_tokens"] == 80 + 90 + 150
    assert done["usage"]["output_tokens"] == 8 + 9 + 15
    assert done["usage"]["cost_usd"] == pytest.approx(0.0008 + 0.0009 + 0.0015)
    assert done["usage"]["complete"] is True


# ---------------------------------------------------------------------------
# Acceptance: per-call usage stays in llm_call events; no double-count in
# turn_end / Log Inspector totals
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_per_call_usage_preserved_and_no_double_count(monkeypatch, tmp_path):
    """Per-call telemetry stays in ``llm_call`` events; ``turn_end`` and the
    harness ``done.usage`` each independently sum to the same total (no
    double-count).

    The TurnLogger aggregates per call into ``turn_end`` for the Log Inspector.
    The harness ``done.usage`` is a SEPARATE accumulator feeding message
    metadata — it must never flow back into the turn log, or the Log Inspector
    would double-count. Asserting both totals equal the per-call sum (and not
    2x) proves they're independent and agree.
    """
    monkeypatch.setenv("NIRVANA_LOGS_DIR", str(tmp_path))

    call = {"n": 0}

    async def fake_acompletion(**kwargs):
        call["n"] += 1
        n = call["n"]

        async def _gen():
            if n == 1:
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"AAPL"}', "c1")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(100, 10, 0.0010)
            elif n == 2:
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"MSFT"}', "c2")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(120, 12, 0.0012)
            else:
                yield _chunk(content="All set.")
                yield _chunk(finish_reason="stop")
                yield _usage_chunk(200, 20, 0.0020)

        return _gen()

    cid = 4242
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _register_get_quote(_build_agent(_mock_db(), conversation_id=cid))
        events = [
            e
            async for e in agent.stream_response(
                [{"role": "user", "content": "quote AAPL and MSFT"}]
            )
        ]

    done = next(e for e in events if e["type"] == "done")
    expected_in = 100 + 120 + 200
    expected_out = 10 + 12 + 20
    expected_cost = 0.0010 + 0.0012 + 0.0020

    # 1. Three per-call llm_call entries, each carrying its own telemetry.
    from app.lib.agent.turn_logger import read_log

    entries = read_log(cid, log_dir=tmp_path)
    llm_calls = [e for e in entries if e.get("event") == "llm_call"]
    assert len(llm_calls) == 3, f"expected 3 per-call entries, got {len(llm_calls)}"
    assert [c["in_tok"] for c in llm_calls] == [100, 120, 200]
    assert [c["out_tok"] for c in llm_calls] == [10, 12, 20]

    # 2. Exactly one turn_end, summed once (not per call, not re-fed by done).
    turn_ends = [e for e in entries if e.get("event") == "turn_end"]
    assert len(turn_ends) == 1, f"expected 1 turn_end, got {len(turn_ends)}"
    only_end = turn_ends[0]
    assert only_end["in_tok"] == expected_in
    assert only_end["out_tok"] == expected_out
    assert only_end["cost"] == pytest.approx(expected_cost)

    # 3. done.usage equals the same sum — not 2x (no double-count via the log).
    assert done["usage"]["input_tokens"] == expected_in
    assert done["usage"]["output_tokens"] == expected_out
    assert done["usage"]["cost_usd"] == pytest.approx(expected_cost)
    assert done["usage"]["complete"] is True


# ---------------------------------------------------------------------------
# Persistence: ChatService stores the cumulative usage dict verbatim
# ---------------------------------------------------------------------------


def _make_conversation():
    conv = MagicMock()
    conv.id = 5
    conv.agent_slug = None
    conv.skill_slugs = None
    conv.custom_instruction_slugs = None
    conv.model = None
    conv.title = None
    return conv


@pytest.mark.asyncio
async def test_stream_chat_persists_cumulative_usage_metadata(monkeypatch):
    """ChatService persists the harness ``done.usage`` dict verbatim as
    assistant-message metadata (#234).

    Pairs with the harness cumulative tests: the harness emits summed tokens +
    cost + a ``complete`` flag on the terminal ``done``; ChatService must store
    that whole dict unchanged so the persisted metadata equals the per-call sum.
    """
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    cumulative_usage = {
        "input_tokens": 420,
        "output_tokens": 42,
        "cost_usd": 0.0042,
        "complete": True,
    }

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {"type": "token", "content": "Full answer"}
            yield {
                "type": "done",
                "content": "Full answer",
                "usage": cumulative_usage,
            }

    svc = ChatService(db=MagicMock(), user_id=1)
    svc.save_user_message = MagicMock()
    svc.save_assistant_message = MagicMock()
    svc.get_conversation_messages = MagicMock(
        return_value=[{"role": "user", "content": "hi"}]
    )
    # No User row → memory extraction path skipped, no interference.
    svc.db.query.return_value.filter.return_value.first.return_value = None

    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)

    async for _ in svc.stream_chat(_make_conversation(), "hi"):
        pass

    svc.save_assistant_message.assert_called_once()
    metadata = svc.save_assistant_message.call_args.kwargs["metadata"]
    assert metadata == {"usage": cumulative_usage}


@pytest.mark.asyncio
async def test_stream_chat_persisted_metadata_equals_sum_of_all_iterations(
    tmp_path, monkeypatch
):
    """End-to-end: the assistant message persisted by ChatService carries
    cumulative usage summed across every LLM call in the turn (#234 AC).

    Two tool-planning iterations + a final prose response. The stored
    assistant-message metadata must equal the sum of all three calls — not
    just the final prose call. Runs the real InvestmentAgent through
    ChatService.stream_chat with LiteLLM mocked and a single isolated READ
    tool injected via ``build_builtin_registry``.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".nirvana").mkdir()

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base
    from app.models.conversation import Conversation
    from app.models.message import Message
    from app.models.user import User
    from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult
    from app.lib.agent.tool_registry import ToolRegistry
    from app.services.chat_service import ChatService

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(
        User(id=1, email="t@t.com", password_hash="x", ai_memory_enabled=False)
    )
    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    async def handler(input, ctx):
        return ToolResult(output={"price": 150})

    def fake_registry():
        reg = ToolRegistry()
        reg.register(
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
        return reg

    call = {"n": 0}

    async def fake_acompletion(**kwargs):
        call["n"] += 1
        n = call["n"]

        async def _gen():
            if n == 1:
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"AAPL"}', "c1")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(100, 10, 0.0010)
            elif n == 2:
                yield _chunk(
                    tool_calls=[
                        _tool_call_delta("get_quote", '{"symbol":"MSFT"}', "c2")
                    ]
                )
                yield _chunk(finish_reason="tool_calls")
                yield _usage_chunk(120, 12, 0.0012)
            else:
                yield _chunk(content="All set.")
                yield _chunk(finish_reason="stop")
                yield _usage_chunk(200, 20, 0.0020)

        return _gen()

    service = ChatService(db, user_id=1)
    with (
        patch(
            "app.lib.agent.harness.litellm.acompletion",
            side_effect=fake_acompletion,
        ),
        patch(
            "app.lib.agent.harness.build_builtin_registry",
            side_effect=fake_registry,
        ),
        patch(
            "app.lib.agent.session_memory.extract_session_summary",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        async for _ in service.stream_chat(conv, "quote AAPL and MSFT"):
            pass

    assistant = db.query(Message).filter(Message.role == "assistant").one()
    usage = assistant.metadata_json["usage"]
    assert usage["input_tokens"] == 100 + 120 + 200
    assert usage["output_tokens"] == 10 + 12 + 20
    assert usage["cost_usd"] == pytest.approx(0.0010 + 0.0012 + 0.0020)
    assert usage["complete"] is True
