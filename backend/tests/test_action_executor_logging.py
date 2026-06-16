"""Tests for state-log integration in ActionExecutor."""

import asyncio
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.state_log import StateLog
from app.models.pending_action import PendingAction
from app.models.user import User
from app.models.watchlist import Watchlist
from app.services.action_executor import ActionExecutor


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


class TestActionExecutorLogging:
    def test_add_to_watchlist_creates_state_log(self, db):
        """Executing add_to_watchlist via _execute_add_to_watchlist should create a state_log entry."""
        wl = Watchlist(name="Test", user_id=1)
        db.add(wl)
        db.commit()
        db.refresh(wl)

        action = PendingAction(
            user_id=1,
            conversation_id=1,
            action_type="add_to_watchlist",
            action_payload={"watchlist_id": wl.id, "symbol": "AAPL"},
            status="pending",
        )
        db.add(action)
        db.commit()
        db.refresh(action)

        executor = ActionExecutor(db, user_id=1)
        result = asyncio.run(executor.execute(action.id))

        assert result.get("success") is True

        logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
        assert len(logs) == 1
        assert logs[0].action_type == "add_to_watchlist"
        assert logs[0].pending_action_id == action.id
        assert logs[0].source == "action_executor"

    def test_rejected_action_does_not_log(self, db):
        """Rejecting an action should NOT create a state_log entry."""
        action = PendingAction(
            user_id=1,
            conversation_id=1,
            action_type="add_to_watchlist",
            action_payload={"watchlist_id": 999, "symbol": "AAPL"},
            status="pending",
        )
        db.add(action)
        db.commit()
        db.refresh(action)

        executor = ActionExecutor(db, user_id=1)
        result = executor.reject(action.id)
        assert result.get("success") is True

        logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
        assert len(logs) == 0


class TestArtifactToolActions:
    def test_confirmed_save_research_lands_on_disk(self, db, tmp_path, monkeypatch):
        """A pending save_research executes through the generic tool path."""
        monkeypatch.setenv("HOME", str(tmp_path))
        from app.lib.files import base, research

        monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
        (tmp_path / ".nirvana").mkdir()
        research._cache.clear()
        research._cache_loaded = False
        research._cache_fingerprint = (0.0, 0)

        action = PendingAction(
            user_id=1,
            conversation_id=1,
            action_type="save_research",
            action_payload={
                "tool_input": {
                    "symbol": "AAPL",
                    "conviction": "high",
                    "body": "## Thesis\nCompounding.",
                }
            },
            status="pending",
        )
        db.add(action)
        db.commit()
        db.refresh(action)

        executor = ActionExecutor(db, user_id=1)
        result = asyncio.run(executor.execute(action.id))

        assert result.get("success") is True
        doc = research.get_research_by_symbol("AAPL")
        assert doc is not None
        assert doc.conviction == "high"
