"""Finalization safety for ChatService.stream_chat (#230).

A mid-stream failure (the harness yields a terminal ``error``/``incomplete``/
``malformed`` after streaming some tokens) must not have its partial output
persisted as a completed assistant message, and must not be followed by an
ordinary service-level ``done``. The failure event is the terminal signal.
"""

import pytest
from unittest.mock import MagicMock


def _make_conversation():
    conv = MagicMock()
    conv.id = 5
    conv.agent_slug = None
    conv.skill_slugs = None
    conv.custom_instruction_slugs = None
    conv.model = None
    return conv


def _service_with_fake_agent(monkeypatch, terminal_event):
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    svc = ChatService(db=MagicMock(), user_id=1)
    svc.save_user_message = MagicMock()
    svc.save_assistant_message = MagicMock()
    svc.get_conversation_messages = MagicMock(
        return_value=[{"role": "user", "content": "hi"}]
    )

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {"type": "token", "content": "partial "}
            yield {"type": "token", "content": "answer"}
            yield terminal_event

    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)
    return svc


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "terminal_event",
    [
        {"type": "error", "message": "API error: boom"},
        {"type": "incomplete", "reason": "length", "content": "partial answer"},
        {"type": "malformed", "reason": "tool_arguments", "tool": "save_view"},
    ],
)
async def test_mid_stream_failure_kept_as_incomplete_not_followed_by_done(
    monkeypatch, terminal_event
):
    """#326 (C189): a failed turn is saved flagged ``incomplete`` instead of
    erased — but it is still terminal (no ordinary ``done``, #230)."""
    svc = _service_with_fake_agent(monkeypatch, terminal_event)

    events = []
    async for event in svc.stream_chat(_make_conversation(), "hi"):
        events.append(event)

    types = [e["type"] for e in events]
    assert "done" not in types, f"failure must not be followed by done: {events}"
    assert terminal_event["type"] in types
    svc.save_assistant_message.assert_called_once()
    args = svc.save_assistant_message.call_args
    assert args.args[1] == "partial answer"
    meta = args.kwargs["metadata"]
    assert meta["status"] == "incomplete"
    assert meta["reason"]


@pytest.mark.asyncio
async def test_clean_done_still_persists_and_terminates(monkeypatch):
    """A clean turn is unaffected: the answer is saved and a ``done`` closes it."""
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    svc = ChatService(db=MagicMock(), user_id=1)
    svc.save_user_message = MagicMock()
    svc.save_assistant_message = MagicMock()
    svc.get_conversation_messages = MagicMock(
        return_value=[{"role": "user", "content": "hi"}]
    )
    # Memory extraction path: no user row → skipped, no interference.
    svc.db.query.return_value.filter.return_value.first.return_value = None

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {"type": "token", "content": "Full "}
            yield {"type": "done", "content": "Full answer", "usage": None}

    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)

    events = []
    async for event in svc.stream_chat(_make_conversation(), "hi"):
        events.append(event)

    svc.save_assistant_message.assert_called_once()
    assert [e["type"] for e in events].count("done") >= 1


@pytest.mark.asyncio
async def test_thinking_is_persisted_with_the_answer(monkeypatch):
    """Streamed thinking is saved in message metadata so a reload shows it (#310)."""
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    svc = ChatService(db=MagicMock(), user_id=1)
    svc.save_user_message = MagicMock()
    svc.save_assistant_message = MagicMock()
    svc.get_conversation_messages = MagicMock(
        return_value=[{"role": "user", "content": "hi"}]
    )
    svc.db.query.return_value.filter.return_value.first.return_value = None

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {"type": "thinking", "content": "Weigh "}
            yield {"type": "thinking", "content": "spreads."}
            yield {"type": "token", "content": "Answer"}
            yield {"type": "done", "content": "Answer", "usage": {"in": 1}}

    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)
    async for _ in svc.stream_chat(_make_conversation(), "hi"):
        pass

    metadata = svc.save_assistant_message.call_args.kwargs["metadata"]
    assert metadata == {"usage": {"in": 1}, "thinking": "Weigh spreads."}


@pytest.mark.asyncio
async def test_incomplete_turn_keeps_thinking_and_tool_records(monkeypatch):
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    svc = ChatService(db=MagicMock(), user_id=1)
    svc.save_user_message = MagicMock()
    svc.save_assistant_message = MagicMock()
    svc.get_conversation_messages = MagicMock(
        return_value=[{"role": "user", "content": "hi"}]
    )

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {"type": "thinking", "content": "Plan the test."}
            yield {"type": "token", "content": "**Plan** ..."}
            yield {"type": "tool_call", "tool": "macro", "input": {"series_id": "BAA"},
                   "tool_use_id": "t1", "activity_text": "Fetching FRED series BAA"}
            yield {"type": "tool_result", "tool": "macro", "output": "{}",
                   "tool_use_id": "t1", "render_hint": None, "handle": "r1"}
            yield {"type": "incomplete", "reason": "timeout", "content": "**Plan** ..."}

    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)
    async for _ in svc.stream_chat(_make_conversation(), "hi"):
        pass

    meta = svc.save_assistant_message.call_args.kwargs["metadata"]
    assert meta["status"] == "incomplete" and meta["reason"] == "timeout"
    assert meta["thinking"] == "Plan the test."
    assert meta["tool_calls"] == [
        {
            "tool": "macro",
            "input": {"series_id": "BAA"},
            "tool_use_id": "t1",
            "activity_text": "Fetching FRED series BAA",
            "status": "done",
            "render_hint": None,
            "handle": "r1",
        }
    ]


def test_history_skips_incomplete_assistant_messages():
    """An incomplete turn is never fed back as a completed answer (#230)."""
    from types import SimpleNamespace

    from app.services.chat_service import ChatService

    rows = [
        SimpleNamespace(role="assistant", content="partial", metadata_json={"status": "incomplete"}),
        SimpleNamespace(role="user", content="q", metadata_json=None),
    ]
    db = MagicMock()
    db.query.return_value.filter.return_value.order_by.return_value.limit.return_value.all.return_value = rows
    msgs = ChatService(db=db, user_id=1).get_conversation_messages(5)
    assert msgs == [{"role": "user", "content": "q"}]


@pytest.mark.asyncio
async def test_failure_before_any_output_is_still_saved_with_its_message(monkeypatch):
    """C190: a rejected key fails before any token. The error must be kept so
    the chat shows it, including after a reload."""
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    svc = ChatService(db=MagicMock(), user_id=1)
    svc.save_user_message = MagicMock()
    svc.save_assistant_message = MagicMock()
    svc.get_conversation_messages = MagicMock(
        return_value=[{"role": "user", "content": "hi"}]
    )

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {
                "type": "error",
                "message": "Your OpenRouter API key was rejected.",
                "kind": "auth/config",
                "action": "settings",
            }

    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)
    async for _ in svc.stream_chat(_make_conversation(), "hi"):
        pass

    args = svc.save_assistant_message.call_args
    assert args.args[1] == ""
    assert args.kwargs["metadata"] == {
        "status": "incomplete",
        "reason": "Your OpenRouter API key was rejected.",
        "action": "settings",
    }


@pytest.mark.asyncio
async def test_cancelled_turn_persists_partial_output_as_incomplete(monkeypatch):
    """C224: cancelling a turn mid-tools must keep streamed assistant text/tool calls in DB."""
    import asyncio
    from app.services import chat_service as cs_mod
    from app.services.chat_service import ChatService

    svc = ChatService(db=MagicMock(), user_id=1)
    svc.save_user_message = MagicMock()
    svc.save_assistant_message = MagicMock()
    svc.get_conversation_messages = MagicMock(
        return_value=[{"role": "user", "content": "Scan my watchlist"}]
    )

    class _FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def stream_response(self, messages, **kwargs):
            yield {"type": "token", "content": "Gathering data..."}
            yield {"type": "tool_call", "tool": "get_market_internals", "input": {}, "tool_use_id": "t1"}
            raise asyncio.CancelledError()

    monkeypatch.setattr(cs_mod, "InvestmentAgent", _FakeAgent)

    with pytest.raises(asyncio.CancelledError):
        async for _ in svc.stream_chat(_make_conversation(), "Scan my watchlist"):
            pass

    svc.save_assistant_message.assert_called_once()
    args = svc.save_assistant_message.call_args
    assert args.args[1] == "Gathering data..."
    meta = args.kwargs["metadata"]
    assert meta["status"] == "incomplete"
    assert meta["reason"] == "cancelled"
    assert meta["tool_calls"][0]["tool"] == "get_market_internals"

