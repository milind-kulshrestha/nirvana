"""Tests for StateLog model and state_log library."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.state_log import StateLog
from app.lib.agent.state_log import record, get_log_entries


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


class TestRecord:
    def test_record_creates_entry(self, db):
        entry = record(
            db,
            user_id=1,
            conversation_id=10,
            action_type="watchlist.add",
            before_snapshot=None,
            after_snapshot={"symbol": "AAPL"},
        )
        assert entry.id is not None
        assert entry.user_id == 1
        assert entry.conversation_id == 10
        assert entry.action_type == "watchlist.add"
        assert entry.before_json is None
        assert entry.after_json == {"symbol": "AAPL"}
        assert entry.source == "harness"
        assert entry.pending_action_id is None
        assert isinstance(entry.applied_at, datetime)

    def test_record_with_before_snapshot(self, db):
        entry = record(
            db,
            user_id=1,
            conversation_id=10,
            action_type="watchlist.remove",
            before_snapshot={"symbol": "AAPL", "watchlist_id": 5},
            after_snapshot=None,
            pending_action_id=42,
            source="manual",
        )
        assert entry.before_json == {"symbol": "AAPL", "watchlist_id": 5}
        assert entry.after_json is None
        assert entry.pending_action_id == 42
        assert entry.source == "manual"


class TestGetLogEntries:
    def test_returns_entries_for_user(self, db):
        record(db, user_id=1, conversation_id=10, action_type="a", before_snapshot=None, after_snapshot=None)
        record(db, user_id=2, conversation_id=20, action_type="b", before_snapshot=None, after_snapshot=None)
        record(db, user_id=1, conversation_id=11, action_type="c", before_snapshot=None, after_snapshot=None)

        entries = get_log_entries(db, user_id=1)
        assert len(entries) == 2
        assert all(e.user_id == 1 for e in entries)

    def test_entries_ordered_by_applied_at(self, db):
        e1 = record(db, user_id=1, conversation_id=10, action_type="first", before_snapshot=None, after_snapshot=None)
        e2 = record(db, user_id=1, conversation_id=10, action_type="second", before_snapshot=None, after_snapshot=None)

        entries = get_log_entries(db, user_id=1)
        assert len(entries) == 2
        assert entries[0].id == e1.id
        assert entries[1].id == e2.id
        assert entries[0].applied_at <= entries[1].applied_at

    def test_filter_by_conversation(self, db):
        record(db, user_id=1, conversation_id=10, action_type="a", before_snapshot=None, after_snapshot=None)
        record(db, user_id=1, conversation_id=20, action_type="b", before_snapshot=None, after_snapshot=None)
        record(db, user_id=1, conversation_id=10, action_type="c", before_snapshot=None, after_snapshot=None)

        entries = get_log_entries(db, user_id=1, conversation_id=10)
        assert len(entries) == 2
        assert all(e.conversation_id == 10 for e in entries)
