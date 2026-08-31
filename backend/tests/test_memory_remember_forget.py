"""Tests for agent-curated memory: remember/forget write path (#128).

These exercise the deliberate write path (agent saves/updates/deletes a
MemoryFact) as opposed to the automatic post-turn LLM extraction. They use a
real in-memory SQLite session so the DB writes, StateLog rows, and dedup logic
are all exercised end to end.
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import pytest

from app.database import Base
from app.lib.agent.builtin_tools import build_builtin_registry
from app.lib.agent.tool_protocol import (
    ToolClassification,
    ToolContext,
)
from app.models.memory_fact import MemoryFact
from app.models.state_log import StateLog


@pytest.fixture
def db():
    import app.models  # noqa: F401 — registers all ORM models

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    from app.models.user import User

    session = Session()
    session.add(User(id=1, email="o@test.com", password_hash="x"))
    session.commit()
    yield session
    session.close()


@pytest.fixture
def ctx(db):
    return ToolContext(db=db, user_id=1, conversation_id=1)


# ── registration + classification ─────────────────────────────────────


def test_remember_and_forget_registered():
    reg = build_builtin_registry()
    assert reg.get("remember_fact") is not None
    assert reg.get("forget_fact") is not None


def test_remember_is_write_forget_is_destructive():
    """remember = additive (auto-allow WRITE); forget = destructive delete (Ask)."""
    reg = build_builtin_registry()
    assert reg.get("remember_fact").classification == ToolClassification.WRITE
    assert reg.get("forget_fact").classification == ToolClassification.DESTRUCTIVE


def test_permission_split_remember_allows_forget_asks():
    """The permission pipeline auto-allows remember and requires Ask for forget.

    Resolves through the same path the harness uses: effective_classification
    (which honors the per-invocation dynamic hook) then resolve().
    """
    from app.lib.agent import permissions

    reg = build_builtin_registry()
    remember = reg.get("remember_fact")
    forget = reg.get("forget_fact")

    remember_decision = permissions.resolve(
        remember,
        {"content": "x", "fact_type": "preference"},
        classification=permissions.effective_classification(
            remember, {"content": "x", "fact_type": "preference"}
        ),
    )
    forget_decision = permissions.resolve(
        forget,
        {"fact_id": 1},
        classification=permissions.effective_classification(forget, {"fact_id": 1}),
    )

    assert isinstance(remember_decision, permissions.Allow), "remember must auto-allow"
    assert isinstance(forget_decision, permissions.Ask), "forget must require Ask"


# ── create ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_remember_creates_fact_and_state_log(ctx, db):
    reg = build_builtin_registry()
    tool = reg.get("remember_fact")

    result = await tool.handler(
        {"content": "never buy airlines", "fact_type": "preference"}, ctx
    )

    assert result.error is None
    facts = db.query(MemoryFact).filter(MemoryFact.user_id == 1).all()
    assert len(facts) == 1
    assert facts[0].content == "never buy airlines"
    assert facts[0].fact_type == "preference"

    logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
    assert len(logs) == 1
    assert logs[0].action_type == "remember_fact"


# ── dedup / update-in-place ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_remember_near_duplicate_updates_in_place(ctx, db):
    """A near-duplicate (difflib ratio > 0.85) updates the existing row rather
    than appending a second fact, and signals updated-not-appended."""
    reg = build_builtin_registry()
    tool = reg.get("remember_fact")

    await tool.handler(
        {"content": "I never buy airline stocks", "fact_type": "preference"}, ctx
    )
    result = await tool.handler(
        {"content": "I never buy airlines stocks", "fact_type": "preference"}, ctx
    )

    facts = db.query(MemoryFact).filter(MemoryFact.user_id == 1).all()
    assert len(facts) == 1, "near-duplicate must update, not append"
    assert facts[0].content == "I never buy airlines stocks"
    # surface: caller can tell it was an update, not a new fact
    assert result.output.get("updated") is True


@pytest.mark.asyncio
async def test_remember_distinct_fact_appends(ctx, db):
    """A distinct fact (ratio <= 0.85) is inserted as a new row."""
    reg = build_builtin_registry()
    tool = reg.get("remember_fact")

    await tool.handler(
        {"content": "I never buy airline stocks", "fact_type": "preference"}, ctx
    )
    result = await tool.handler(
        {"content": "I prefer dividend growth ETFs", "fact_type": "preference"}, ctx
    )

    facts = db.query(MemoryFact).filter(MemoryFact.user_id == 1).all()
    assert len(facts) == 2
    assert result.output.get("updated") is False


@pytest.mark.asyncio
async def test_dedup_scoped_to_same_fact_type(ctx, db):
    """Similar content under a different fact_type is NOT a duplicate."""
    reg = build_builtin_registry()
    tool = reg.get("remember_fact")

    await tool.handler(
        {"content": "I never buy airline stocks", "fact_type": "preference"}, ctx
    )
    await tool.handler(
        {"content": "I never buy airline stocks", "fact_type": "strategy"}, ctx
    )

    facts = db.query(MemoryFact).filter(MemoryFact.user_id == 1).all()
    assert len(facts) == 2


# ── fact_type validation ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_remember_rejects_out_of_enum_fact_type(ctx, db):
    """fact_type must be one of the FactType enum values; anything else errors
    and writes nothing."""
    reg = build_builtin_registry()
    tool = reg.get("remember_fact")

    result = await tool.handler(
        {"content": "something", "fact_type": "not_a_real_type"}, ctx
    )

    assert result.error is not None
    assert db.query(MemoryFact).count() == 0
    assert db.query(StateLog).count() == 0


# ── forget ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_forget_deletes_fact_and_state_log(ctx, db):
    fact = MemoryFact(user_id=1, fact_type="preference", content="stale fact")
    db.add(fact)
    db.commit()
    db.refresh(fact)
    fact_id = fact.id

    reg = build_builtin_registry()
    tool = reg.get("forget_fact")
    result = await tool.handler({"fact_id": fact_id}, ctx)

    assert result.error is None
    assert db.query(MemoryFact).filter(MemoryFact.id == fact_id).first() is None
    logs = db.query(StateLog).filter(StateLog.action_type == "forget_fact").all()
    assert len(logs) == 1


@pytest.mark.asyncio
async def test_forget_missing_fact_errors(ctx, db):
    reg = build_builtin_registry()
    tool = reg.get("forget_fact")
    result = await tool.handler({"fact_id": 9999}, ctx)

    assert result.error is not None
    assert db.query(StateLog).count() == 0


@pytest.mark.asyncio
async def test_forget_scoped_to_user(ctx, db):
    """A user cannot delete another user's fact."""
    from app.models.user import User

    db.add(User(id=2, email="other@test.com", password_hash="x"))
    db.commit()
    other = MemoryFact(user_id=2, fact_type="preference", content="not yours")
    db.add(other)
    db.commit()
    db.refresh(other)

    reg = build_builtin_registry()
    tool = reg.get("forget_fact")
    result = await tool.handler({"fact_id": other.id}, ctx)

    assert result.error is not None
    assert db.query(MemoryFact).filter(MemoryFact.id == other.id).first() is not None
