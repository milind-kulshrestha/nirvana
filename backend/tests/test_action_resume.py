"""Tests for the confirm-action → agent-resume path (GH #19).

After an ``Ask``-gated action is confirmed, the tool must execute (committing the
mutation + a StateLog row) AND the agent must re-enter its streaming loop so it
sees the result and can continue its plan. Covers both the harness
``resume_context`` plumbing and the ``ChatService.resume_after_action`` glue.
"""

import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.user import User
from app.models.conversation import Conversation
from app.models.pending_action import PendingAction
from app.models.state_log import StateLog
from app.models.watchlist import Watchlist


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    user = User(id=1, email="test@test.com", password_hash="x")
    session.add(user)
    session.commit()
    yield session
    session.close()


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = None
    chunk._hidden_params = {"response_cost": None}
    return chunk


def _make_usage_chunk(prompt_tokens=10, completion_tokens=5, response_cost=0.001):
    """Final LiteLLM usage chunk: empty choices, populated usage + real cost."""
    chunk = MagicMock()
    chunk.choices = []
    chunk.usage = MagicMock(
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
    )
    chunk._hidden_params = {"response_cost": response_cost}
    return chunk


@pytest.mark.asyncio
async def test_resume_context_feeds_tool_result_into_prompt():
    """``resume_context`` seeds the executed tool result into the next LLM call."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG
    from app.lib.agent.tool_registry import ToolRegistry
    from app.lib.agent.tool_protocol import ToolContext

    captured = {}

    async def fake_acompletion(**kwargs):
        captured["messages"] = kwargs["messages"]

        async def _gen():
            yield _make_chunk(content="Created your watchlist.")
            yield _make_chunk(finish_reason="stop")
            yield _make_usage_chunk()

        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = InvestmentAgent.__new__(InvestmentAgent)
        agent.user_id = 1
        agent.db = db
        agent.conversation_id = None
        agent.model = "anthropic/claude-sonnet-4-6"
        agent.system_prompt = "You are helpful."
        agent.skill_manager = MagicMock()
        agent.config = DEFAULT_HARNESS_CONFIG
        agent.registry = ToolRegistry()
        agent.tool_context = ToolContext(db=db, user_id=1)

        events = []
        async for event in agent.stream_response(
            [{"role": "user", "content": "make a tech watchlist"}],
            resume_context={
                "tool_name": "create_watchlist",
                "tool_input": {"name": "Tech"},
                "result": '{"id": 5, "name": "Tech", "status": "created"}',
            },
        ):
            events.append(event)

    # The resumed first LLM call must carry the executed tool result so the
    # agent can continue rather than re-proposing the action.
    prompt_text = " ".join(str(m.get("content", "")) for m in captured["messages"])
    assert "create_watchlist" in prompt_text
    assert "Tech" in prompt_text
    # The agent continued and produced a normal answer (no dead end).
    done = next(e for e in events if e["type"] == "done")
    assert "Created your watchlist." in done["content"]


@pytest.mark.asyncio
async def test_resume_after_action_executes_and_resumes(db, tmp_path, monkeypatch):
    """End-to-end: confirm executes the tool, logs state, and resumes the agent."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".nirvana").mkdir()

    from app.services.chat_service import ChatService

    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    # The watchlist composite confirms under action_type="watchlist" with the
    # operation carried in tool_input (epic #217 / #218).
    action = PendingAction(
        user_id=1,
        conversation_id=conv.id,
        action_type="watchlist",
        action_payload={
            "tool_input": {"operation": "create", "name": "Semis"},
            "trigger": "user_turn",
        },
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="All set — Semis is ready.")
            yield _make_chunk(finish_reason="stop")
            yield _make_usage_chunk()

        return _gen()

    service = ChatService(db, user_id=1)
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = []
        async for event in service.resume_after_action(action.id):
            events.append(event)

    types = [e["type"] for e in events]

    # 1. action_executed emitted first (frontend refresh signal).
    assert "action_executed" in types
    executed = next(e for e in events if e["type"] == "action_executed")
    assert executed["action_type"] == "watchlist"
    assert executed["action_id"] == action.id

    # 2. The mutation actually committed.
    wl = db.query(Watchlist).filter(Watchlist.user_id == 1).first()
    assert wl is not None
    assert wl.name == "Semis"

    # 3. A StateLog row records the confirmed action.
    logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
    assert len(logs) == 1
    assert logs[0].action_type == "watchlist"
    assert logs[0].pending_action_id == action.id

    # 4. The action is no longer pending.
    db.refresh(action)
    assert action.status == "executed"

    # 5. The agent resumed and produced a continuation.
    assert "done" in types
    assert any(e["type"] == "token" for e in events)


@pytest.mark.asyncio
async def test_resume_after_action_rejects_unknown_action(db):
    """Confirming a missing/processed action yields an error, not a crash."""
    from app.services.chat_service import ChatService

    service = ChatService(db, user_id=1)
    events = []
    async for event in service.resume_after_action(99999):
        events.append(event)

    assert events == [
        {"type": "error", "message": "Action not found or already processed"}
    ]


@pytest.mark.asyncio
async def test_resume_add_to_watchlist_routes_to_tool_not_legacy_handler(
    db, tmp_path, monkeypatch
):
    """A confirmed watchlist ``add`` must run through the builtin tool registry
    (GH #19). The composite confirms under action_type="watchlist" with the op
    in tool_input, which routes to ``handle_add_to_watchlist`` and persists —
    the legacy ``_execute_*`` collision path no longer applies (epic #217)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".nirvana").mkdir()

    from app.models.watchlist_item import WatchlistItem
    from app.services.chat_service import ChatService

    conv = Conversation(user_id=1, title="t")
    wl = Watchlist(user_id=1, name="Tech")
    db.add_all([conv, wl])
    db.commit()
    db.refresh(conv)
    db.refresh(wl)

    action = PendingAction(
        user_id=1,
        conversation_id=conv.id,
        action_type="watchlist",
        action_payload={
            "tool_input": {
                "operation": "add",
                "watchlist_id": wl.id,
                "symbol": "AAPL",
            },
            "trigger": "user_turn",
        },
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="Added AAPL.")
            yield _make_chunk(finish_reason="stop")
            yield _make_usage_chunk()

        return _gen()

    service = ChatService(db, user_id=1)
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = [e async for e in service.resume_after_action(action.id)]

    types = [e["type"] for e in events]
    assert "error" not in types
    assert "action_executed" in types

    # The symbol was actually added (legacy handler would have raised → rejected).
    item = (
        db.query(WatchlistItem)
        .filter(WatchlistItem.watchlist_id == wl.id, WatchlistItem.symbol == "AAPL")
        .first()
    )
    assert item is not None
    db.refresh(action)
    assert action.status == "executed"


@pytest.mark.asyncio
async def test_resume_tool_error_feeds_failure_back_to_agent(db, tmp_path, monkeypatch):
    """A confirmed action whose tool errors must not dead-end (GH #28).

    Instead of yielding a bare ``error`` and returning, ``resume_after_action``
    emits ``action_failed`` (so the UI clears the chip and surfaces the error)
    AND re-enters the harness with the tool error fed in as the result, so the
    agent can react (apologize, retry, propose an alternative). No StateLog
    success is recorded — the mutation never happened.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".nirvana").mkdir()

    from app.services.chat_service import ChatService

    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    # watchlist_id that does not exist → handle_add_to_watchlist returns error.
    action = PendingAction(
        user_id=1,
        conversation_id=conv.id,
        action_type="watchlist",
        action_payload={
            "tool_input": {
                "operation": "add",
                "watchlist_id": 99999,
                "symbol": "AAPL",
            },
            "trigger": "user_turn",
        },
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    # The service makes follow-up LLM calls (memory extraction) after the resume
    # turn, so capture every call's messages, not just the last.
    calls = []

    async def fake_acompletion(**kwargs):
        calls.append(kwargs["messages"])

        async def _gen():
            yield _make_chunk(
                content="That watchlist doesn't exist — want me to create it?"
            )
            yield _make_chunk(finish_reason="stop")
            yield _make_usage_chunk()

        return _gen()

    service = ChatService(db, user_id=1)
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        events = [e async for e in service.resume_after_action(action.id)]

    types = [e["type"] for e in events]

    # 1. The failure is signalled to the frontend (clears the chip, shows error).
    assert "action_failed" in types
    failed = next(e for e in events if e["type"] == "action_failed")
    assert failed["action_id"] == action.id
    assert failed["action_type"] == "watchlist"
    assert failed["message"] == "Watchlist not found"

    # 2. No bare dead-end error event.
    assert "error" not in types

    # 3. The agent re-entered and produced a continuation.
    assert "done" in types
    assert any(e["type"] == "token" for e in events)

    # 4. The tool error was fed into the resumed prompt so the agent could react.
    all_prompt_text = " ".join(
        str(m.get("content", "")) for messages in calls for m in messages
    )
    assert "Watchlist not found" in all_prompt_text

    # 5. The mutation never happened — no *success* row — but the failure is
    # now durably audited as a single rejection row (GH #60).
    logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
    assert len(logs) == 1
    assert logs[0].source == "action_executor"
    assert logs[0].after_json == {
        "error": "Watchlist not found",
        "status": "failed",
    }
    db.refresh(action)
    assert action.status == "failed"


@pytest.mark.asyncio
async def test_resume_anchors_on_user_query_not_assistant_preamble(
    db, tmp_path, monkeypatch
):
    """When the proposing turn saved an assistant preamble, resume must anchor on
    the user's request — not feed the assistant's own text back as the query, and
    not emit two consecutive user-role turns to the API."""
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".nirvana").mkdir()

    from app.models.message import Message
    from app.services.chat_service import ChatService

    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    db.add_all(
        [
            Message(conversation_id=conv.id, role="user", content="Make a Tech list"),
            Message(
                conversation_id=conv.id,
                role="assistant",
                content="Sure, creating it now.",
            ),
        ]
    )
    action = PendingAction(
        user_id=1,
        conversation_id=conv.id,
        action_type="create_watchlist",
        action_payload={
            "tool_input": {"name": "Tech"},
            "trigger": "user_turn",
        },
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    captured = {}

    async def fake_acompletion(**kwargs):
        captured["messages"] = kwargs["messages"]

        async def _gen():
            yield _make_chunk(content="Done.")
            yield _make_chunk(finish_reason="stop")
            yield _make_usage_chunk()

        return _gen()

    service = ChatService(db, user_id=1)
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        async for _ in service.resume_after_action(action.id):
            pass

    msgs = captured["messages"]
    roles = [m["role"] for m in msgs]
    # No two consecutive user turns.
    assert not any(
        roles[i] == "user" and roles[i + 1] == "user" for i in range(len(roles) - 1)
    )
    # The user's request anchors the resume, not the assistant preamble.
    joined = " ".join(str(m.get("content", "")) for m in msgs)
    assert "Make a Tech list" in joined


@pytest.mark.asyncio
async def test_double_confirm_resumes_once(db, tmp_path, monkeypatch):
    """A second resume of an already-executed action must not call the LLM (#230).

    Characterizes the resume-once guarantee against the permission-suspend fix:
    ``ActionExecutor.execute`` flips ``pending``→``executed`` and
    ``resume_after_action`` returns early when ``status != "pending"``. A double
    confirm (double-click, duplicate resolution) therefore runs the tool + LLM
    exactly once; the second resolution is bounced as already-processed.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".nirvana").mkdir()

    from app.services.chat_service import ChatService

    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    action = PendingAction(
        user_id=1,
        conversation_id=conv.id,
        action_type="watchlist",
        action_payload={
            "tool_input": {"operation": "create", "name": "Semis"},
            "trigger": "user_turn",
        },
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    call_count = 0

    async def fake_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1

        async def _gen():
            yield _make_chunk(content="All set.")
            yield _make_chunk(finish_reason="stop")
            yield _make_usage_chunk()

        return _gen()

    service = ChatService(db, user_id=1)
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        _ = [e async for e in service.resume_after_action(action.id)]
        calls_after_first = call_count
        events2 = [e async for e in service.resume_after_action(action.id)]

    assert calls_after_first >= 1, "first resume must call the LLM"
    assert call_count == calls_after_first, "second resume must not call the LLM"
    # The second resolution is bounced, not re-executed.
    assert any(
        e["type"] == "error" and "already processed" in e["message"] for e in events2
    )


@pytest.mark.asyncio
async def test_duplicate_resume_is_logged(db, tmp_path, monkeypatch):
    """The bounced duplicate resolution is visible in telemetry (#230).

    Alongside the ``waiting_for_action`` wait/resume transitions, the
    already-processed bounce must emit a ``duplicate_resume_rejected`` context
    event so a double-resume cascade is auditable from the turn log.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".nirvana").mkdir()

    from app.services.chat_service import ChatService
    from app.lib.agent.turn_logger import read_log

    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    action = PendingAction(
        user_id=1,
        conversation_id=conv.id,
        action_type="watchlist",
        action_payload={
            "tool_input": {"operation": "create", "name": "Semis"},
            "trigger": "user_turn",
        },
        status="pending",
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(content="All set.")
            yield _make_chunk(finish_reason="stop")
            yield _make_usage_chunk()

        return _gen()

    service = ChatService(db, user_id=1)
    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        _ = [e async for e in service.resume_after_action(action.id)]
        _ = [e async for e in service.resume_after_action(action.id)]

    entries = read_log(conv.id)
    rejected = [
        e
        for e in entries
        if e.get("event") == "context_event"
        and e.get("kind") == "duplicate_resume_rejected"
    ]
    assert len(rejected) == 1
    assert rejected[0]["action_id"] == action.id
    assert rejected[0]["status"] == "executed"
