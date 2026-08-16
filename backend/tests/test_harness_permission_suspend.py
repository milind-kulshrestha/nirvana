"""Permission-suspend slice of #230.

After an ``Ask`` gate proposes an action the turn must park (Task 1, covered in
``test_write_tool_confirmation``). These tests lock the two remaining loop holes:

- idempotent pending creation — an identical re-proposal reuses the open row
  rather than spawning a duplicate ``pending`` row (Task 2), and
- approved-but-failed policy — a payload that already ``failed`` is denied with a
  terminal error instead of being re-proposed forever (Task 3).
"""

import json
import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.user import User
from app.models.conversation import Conversation
from app.models.pending_action import PendingAction
from app.lib.agent.tool_protocol import (
    MutationTrigger,
    Tool,
    ToolResult,
    ToolClassification,
    ToolContext,
)
from app.lib.agent.tool_registry import ToolRegistry


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="test@test.com", password_hash="x"))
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
    return chunk


def _save_view_call(call_id, index=0, view="Tech"):
    tc = MagicMock()
    tc.index = index
    tc.id = call_id
    tc.function = MagicMock()
    tc.function.name = "save_view"
    tc.function.arguments = json.dumps({"view": view})
    return tc


def _build_agent(db, conv_id, fake_acompletion):
    """Wire an InvestmentAgent around a real session with a WRITE ``save_view``."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG

    registry = ToolRegistry()

    async def save_view_handler(tool_input, ctx):
        return ToolResult(output={"saved": tool_input.get("view")})

    registry.register(
        Tool(
            name="save_view",
            description="Save a view",
            input_schema={},
            classification=ToolClassification.WRITE,
            handler=save_view_handler,
        )
    )

    ctx = ToolContext(
        db=db,
        user_id=1,
        conversation_id=conv_id,
        trigger=MutationTrigger.USER_TURN,
    )
    agent = InvestmentAgent.__new__(InvestmentAgent)
    agent.user_id = 1
    agent.db = db
    agent.conversation_id = conv_id
    agent.model = "anthropic/claude-sonnet-4-6"
    agent.system_prompt = "You are helpful."
    agent.registry = registry
    agent.tool_context = ctx
    agent.skill_manager = MagicMock()
    agent.config = DEFAULT_HARNESS_CONFIG
    return agent


@pytest.mark.asyncio
async def test_duplicate_ask_reuses_single_pending_row(db):
    """Two identical ``Ask`` proposals create exactly one PendingAction row."""
    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    async def fake_acompletion(**kwargs):
        # One response proposing the identical save_view twice. The turn parks
        # after the serial queue, so the model is never called again.
        async def _gen():
            yield _make_chunk(
                tool_calls=[
                    _save_view_call("call_1", index=0),
                    _save_view_call("call_2", index=1),
                ]
            )
            yield _make_chunk(finish_reason="tool_calls")

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db, conv.id, fake_acompletion)
        events = [
            e
            async for e in agent.stream_response(
                [{"role": "user", "content": "save the tech view"}]
            )
        ]

    rows = db.query(PendingAction).filter_by(conversation_id=conv.id).all()
    assert len(rows) == 1
    assert "waiting_for_action" in [e["type"] for e in events]


@pytest.mark.asyncio
async def test_failed_action_is_denied_not_reproposed(db):
    """A payload that already ``failed`` is denied, not re-proposed as pending."""
    conv = Conversation(user_id=1, title="t")
    db.add(conv)
    db.commit()
    db.refresh(conv)

    db.add(
        PendingAction(
            user_id=1,
            conversation_id=conv.id,
            action_type="save_view",
            action_payload={
                "tool_input": {"view": "Tech"},
                "trigger": MutationTrigger.USER_TURN.value,
            },
            status="failed",
        )
    )
    db.commit()

    async def fake_acompletion(**kwargs):
        async def _gen():
            yield _make_chunk(tool_calls=[_save_view_call("call_1")])
            yield _make_chunk(finish_reason="tool_calls")

        return _gen()

    with patch(
        "app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion
    ):
        agent = _build_agent(db, conv.id, fake_acompletion)
        events = [
            e
            async for e in agent.stream_response(
                [{"role": "user", "content": "save the tech view"}]
            )
        ]

    # No new pending row for an action that already failed.
    assert db.query(PendingAction).filter_by(status="pending").count() == 0
    # The agent is handed a terminal error, not a confirm chip.
    assert "waiting_for_action" not in [e["type"] for e in events]
    tr = next(
        e for e in events if e["type"] == "tool_result" and e["tool"] == "save_view"
    )
    assert "already failed" in tr["output"]
