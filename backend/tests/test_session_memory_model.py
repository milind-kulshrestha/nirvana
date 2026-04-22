"""Tests for session_memory column on Conversation (F-M4)."""
import json
import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.conversation import Conversation


@pytest.fixture
def test_db():
    """In-memory SQLite for model tests."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    yield db
    db.close()


@pytest.fixture
def user(test_db):
    from app.models.user import User
    u = User(email="test@test.com", password_hash="x")
    test_db.add(u)
    test_db.commit()
    return u


class TestSessionMemoryColumn:
    def test_column_exists(self, test_db):
        inspector = inspect(test_db.bind)
        columns = {c["name"] for c in inspector.get_columns("conversations")}
        assert "session_memory" in columns

    def test_defaults_to_none(self, test_db, user):
        conv = Conversation(user_id=user.id, title="Test")
        test_db.add(conv)
        test_db.commit()
        test_db.refresh(conv)
        assert conv.session_memory is None

    def test_stores_and_retrieves_json(self, test_db, user):
        summary = {"summary": "User asked about AAPL", "key_facts": ["bullish on tech"]}
        conv = Conversation(user_id=user.id, title="Test", session_memory=summary)
        test_db.add(conv)
        test_db.commit()
        test_db.refresh(conv)
        assert conv.session_memory["summary"] == "User asked about AAPL"
        assert len(conv.session_memory["key_facts"]) == 1

    def test_update_session_memory(self, test_db, user):
        conv = Conversation(user_id=user.id, title="Test")
        test_db.add(conv)
        test_db.commit()
        conv.session_memory = {"summary": "Updated"}
        test_db.commit()
        test_db.refresh(conv)
        assert conv.session_memory["summary"] == "Updated"
