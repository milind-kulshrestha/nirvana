"""Tests for /api/memory routes (thread-memory drawer surface)."""
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routes.auth import get_current_user
from app.routes import memory as memory_routes


def _make_app(db_session_factory, user):
    test_app = FastAPI()

    def override_get_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.include_router(memory_routes.router, prefix="/api/memory")
    return test_app


@pytest.fixture
def db_setup():
    import app.models  # noqa: F401 — registers all ORM models
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    from app.models.user import User
    from app.models.conversation import Conversation
    from app.models.memory_fact import MemoryFact

    db = Session()
    db.add_all([
        User(id=1, email="o@test.com", password_hash="x"),
        User(id=2, email="other@test.com", password_hash="x"),
    ])
    db.commit()

    db.add_all([
        Conversation(id=10, user_id=1, title="Thread A", session_memory={"focus": "BTC"}),
        Conversation(id=11, user_id=2, title="Other's thread", session_memory={"focus": "leaked?"}),
    ])
    db.commit()

    db.add_all([
        MemoryFact(
            user_id=1, conversation_id=10,
            fact_type="preference", content="prefers terse output",
            created_at=datetime(2026, 5, 1),
        ),
        MemoryFact(
            user_id=1, conversation_id=10,
            fact_type="topic", content="watching NVDA",
            created_at=datetime(2026, 5, 2),
        ),
        # User-global fact — must NOT appear in the conversation-scoped response.
        MemoryFact(
            user_id=1, conversation_id=None,
            fact_type="profile", content="user is a quant trader",
        ),
        # Other user's fact — must NOT appear either.
        MemoryFact(
            user_id=2, conversation_id=11,
            fact_type="topic", content="leak check",
        ),
    ])
    db.commit()
    db.close()

    # Return detached User stand-ins so the dependency override doesn't depend
    # on a live session.
    owner = User(id=1, email="o@test.com", password_hash="x")
    other = User(id=2, email="other@test.com", password_hash="x")
    return Session, owner, other


def test_get_conversation_memory_returns_session_and_scoped_facts(db_setup):
    Session, owner, _ = db_setup
    client = TestClient(_make_app(Session, owner))

    resp = client.get("/api/memory/conversations/10")
    assert resp.status_code == 200
    body = resp.json()

    assert body["session_memory"] == {"focus": "BTC"}
    # Two thread-scoped facts; the user-global one is excluded.
    assert len(body["facts"]) == 2
    contents = {f["content"] for f in body["facts"]}
    assert contents == {"prefers terse output", "watching NVDA"}
    # Ordered newest-first.
    assert body["facts"][0]["content"] == "watching NVDA"


def test_get_conversation_memory_other_users_thread_is_404(db_setup):
    Session, owner, _ = db_setup
    client = TestClient(_make_app(Session, owner))

    resp = client.get("/api/memory/conversations/11")  # other user's conv
    assert resp.status_code == 404


def test_clear_session_memory_sets_null(db_setup):
    Session, owner, _ = db_setup
    client = TestClient(_make_app(Session, owner))

    resp = client.delete("/api/memory/conversations/10/session-memory")
    assert resp.status_code == 204

    # Verify via re-read
    resp = client.get("/api/memory/conversations/10")
    assert resp.json()["session_memory"] is None
    # Facts untouched.
    assert len(resp.json()["facts"]) == 2


def test_clear_session_memory_other_users_thread_is_404(db_setup):
    Session, owner, _ = db_setup
    client = TestClient(_make_app(Session, owner))
    resp = client.delete("/api/memory/conversations/11/session-memory")
    assert resp.status_code == 404


def test_delete_fact_removes_owned_fact(db_setup):
    Session, owner, _ = db_setup
    client = TestClient(_make_app(Session, owner))

    # Get the IDs first
    facts = client.get("/api/memory/conversations/10").json()["facts"]
    target_id = facts[0]["id"]

    resp = client.delete(f"/api/memory/facts/{target_id}")
    assert resp.status_code == 204

    remaining = client.get("/api/memory/conversations/10").json()["facts"]
    assert len(remaining) == 1
    assert remaining[0]["id"] != target_id


def test_delete_other_users_fact_is_404(db_setup):
    Session, owner, other = db_setup
    client = TestClient(_make_app(Session, owner))

    # Find the other user's fact via a query through the session factory
    db = Session()
    from app.models.memory_fact import MemoryFact
    other_fact = db.query(MemoryFact).filter(MemoryFact.user_id == other.id).first()
    db.close()
    assert other_fact is not None

    resp = client.delete(f"/api/memory/facts/{other_fact.id}")
    assert resp.status_code == 404


def test_get_memory_empty_session_returns_null(db_setup):
    Session, owner, _ = db_setup

    db = Session()
    from app.models.conversation import Conversation
    c = Conversation(id=20, user_id=owner.id, title="Empty", session_memory=None)
    db.add(c)
    db.commit()
    db.close()

    client = TestClient(_make_app(Session, owner))
    resp = client.get("/api/memory/conversations/20")
    assert resp.status_code == 200
    assert resp.json()["session_memory"] is None
    assert resp.json()["facts"] == []
