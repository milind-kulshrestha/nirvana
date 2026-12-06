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
async def test_mid_stream_failure_not_persisted_or_followed_by_done(
    monkeypatch, terminal_event
):
    svc = _service_with_fake_agent(monkeypatch, terminal_event)

    events = []
    async for event in svc.stream_chat(_make_conversation(), "hi"):
        events.append(event)

    types = [e["type"] for e in events]
    # Partial, untrusted output must not be saved as a completed assistant message.
    svc.save_assistant_message.assert_not_called()
    # The failure event is terminal — not followed by an ordinary ``done``.
    assert "done" not in types, f"failure must not be followed by done: {events}"
    assert terminal_event["type"] in types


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
