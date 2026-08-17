"""Tests for state-log integration in ActionExecutor."""

import asyncio
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.agent.tool_protocol import ToolResult
from app.models.state_log import StateLog
from app.models.pending_action import PendingAction
from app.models.user import User
from app.models.watchlist import Watchlist
from app.services.action_executor import ActionExecutor


class _FakeTool:
    """Minimal stand-in for a registry Tool — only the handler is exercised."""

    def __init__(self, handler):
        self.handler = handler


class _FakeRegistry:
    def __init__(self, tools):
        self._tools = tools

    def get(self, name):
        return self._tools.get(name)


def _patch_registry(monkeypatch, tools):
    """Force ActionExecutor's tool path to resolve against ``tools``."""
    import app.lib.agent.builtin_tools as builtin_tools

    monkeypatch.setattr(
        builtin_tools, "build_builtin_registry", lambda: _FakeRegistry(tools)
    )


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


class TestActionExecutorRejectionLogging:
    """All four confirmed-action failure paths must leave one audit row.

    Regression for #60: ActionExecutor previously wrote to state_log only on
    success, so confirmed-action failures left no durable trace.
    """

    def _pending_tool_action(self, db, action_type, tool_input=None):
        action = PendingAction(
            user_id=1,
            conversation_id=1,
            action_type=action_type,
            action_payload={
                "tool_input": tool_input or {},
                "trigger": "user_turn",
            },
            status="pending",
        )
        db.add(action)
        db.commit()
        db.refresh(action)
        return action

    def test_tool_result_error_logs_one_rejection(self, db, monkeypatch):
        """Handler returning ToolResult(error=...) writes exactly one rejection row."""

        async def boom(_input, _ctx):
            return ToolResult(error="provider exploded")

        _patch_registry(monkeypatch, {"flaky_tool": _FakeTool(boom)})
        action = self._pending_tool_action(db, "flaky_tool")

        executor = ActionExecutor(db, user_id=1)
        result = asyncio.run(executor.execute(action.id))
        assert result.get("error") == "provider exploded"

        logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
        assert len(logs) == 1
        entry = logs[0]
        assert entry.action_type == "flaky_tool"
        assert entry.source == "action_executor"
        assert entry.before_json is None
        assert entry.after_json == {"error": "provider exploded", "status": "failed"}
        assert entry.pending_action_id == action.id

    def test_tool_exception_logs_one_rejection(self, db, monkeypatch):
        """Handler raising an exception writes exactly one rejection row."""

        async def explode(_input, _ctx):
            raise RuntimeError("kaboom")

        _patch_registry(monkeypatch, {"raising_tool": _FakeTool(explode)})
        action = self._pending_tool_action(db, "raising_tool")

        executor = ActionExecutor(db, user_id=1)
        result = asyncio.run(executor.execute(action.id))
        assert result.get("error") == "kaboom"

        logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
        assert len(logs) == 1
        assert logs[0].action_type == "raising_tool"
        assert logs[0].source == "action_executor"
        assert logs[0].before_json is None
        assert logs[0].after_json == {"error": "kaboom", "status": "failed"}

    def test_unknown_tool_logs_one_rejection(self, db, monkeypatch):
        """An unresolved tool name writes exactly one rejection row."""
        _patch_registry(monkeypatch, {})
        action = self._pending_tool_action(db, "ghost_tool")

        executor = ActionExecutor(db, user_id=1)
        result = asyncio.run(executor.execute(action.id))
        assert result.get("error") == "Unknown tool: ghost_tool"

        logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
        assert len(logs) == 1
        assert logs[0].action_type == "ghost_tool"
        assert logs[0].source == "action_executor"
        assert logs[0].before_json is None
        assert logs[0].after_json == {
            "error": "Unknown tool: ghost_tool",
            "status": "failed",
        }

    def test_legacy_handler_exception_logs_one_rejection(self, db):
        """A raising legacy _execute_<type> handler writes exactly one rejection row."""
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
        result = asyncio.run(executor.execute(action.id))
        assert result.get("error") == "Watchlist not found"

        logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
        assert len(logs) == 1
        assert logs[0].action_type == "add_to_watchlist"
        assert logs[0].source == "action_executor"
        assert logs[0].before_json is None
        assert logs[0].after_json == {
            "error": "Watchlist not found",
            "status": "failed",
        }


class TestArtifactToolActions:
    def test_confirmed_workspace_research_save_lands_on_disk(
        self, db, tmp_path, monkeypatch
    ):
        """A pending workspace save (template=research) executes through the
        generic tool path and composes a view on disk (#223)."""
        monkeypatch.setenv("HOME", str(tmp_path))
        from app.lib.files import base, research, views

        monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
        (tmp_path / ".nirvana").mkdir()
        for mod in (research, views):
            mod._cache.clear()
            mod._cache_loaded = False
            mod._cache_fingerprint = (0.0, 0)

        action = PendingAction(
            user_id=1,
            conversation_id=1,
            action_type="workspace",
            action_payload={
                "tool_input": {
                    "operation": "save",
                    "template": "research",
                    "symbol": "AAPL",
                    "conviction": "high",
                    "body": "## Thesis\nCompounding.",
                },
                "trigger": "user_turn",
            },
            status="pending",
        )
        db.add(action)
        db.commit()
        db.refresh(action)

        executor = ActionExecutor(db, user_id=1)
        result = asyncio.run(executor.execute(action.id))

        assert result.get("success") is True
        view = views.get_view("aapl")
        assert view is not None
        assert view.conviction == "high"
