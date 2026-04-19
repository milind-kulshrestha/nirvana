# Phase 1: Audit & Safety Floor — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Every dashboard mutation is logged in an append-only state log, and every tool invocation passes through a typed permission pipeline that emits a visible decision event in the stream.

**Architecture:** Three new modules — `permissions.py` (typed Decision union + rule resolver), `state_log.py` (append-only mutation logger), and a new `StateLog` SQLAlchemy model. The harness delegates to `permissions.resolve()` before executing any tool, and calls `state_log.record()` after every write-tool execution. The `ActionExecutor` (approval path) also logs through `state_log.record()`.

**Tech Stack:** Python 3.11, SQLAlchemy (SQLite), pytest + pytest-asyncio, dataclasses

**Test runner:** `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest` (run from `backend/` directory)

---

## Task 1: Typed Permission Decision Union

**Files:**
- Create: `backend/app/lib/agent/permissions.py`
- Test: `backend/tests/test_permissions.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_permissions.py
"""Tests for typed permission pipeline (IP10, P3)."""
import pytest
from app.lib.agent.permissions import Allow, Deny, Ask, resolve
from app.lib.agent.tool_protocol import Tool, ToolClassification, ToolResult


async def _noop(input, ctx):
    return ToolResult(output="ok")


def _tool(name: str, classification: ToolClassification) -> Tool:
    return Tool(
        name=name, description="test", input_schema={},
        classification=classification, handler=_noop,
    )


class TestDecisionTypes:
    def test_allow_carries_source(self):
        d = Allow(source="config:allow")
        assert d.source == "config:allow"
        assert d.is_allowed

    def test_deny_carries_message(self):
        d = Deny(source="config:deny", message="blocked by rule")
        assert not d.is_allowed
        assert d.message == "blocked by rule"

    def test_ask_is_not_allowed(self):
        d = Ask(source="classification")
        assert not d.is_allowed


class TestResolveDefaults:
    """resolve() with empty config falls back to classification-based rules."""

    def test_read_tool_allowed(self):
        tool = _tool("get_quote", ToolClassification.READ)
        decision = resolve(tool, {}, config={})
        assert isinstance(decision, Allow)

    def test_write_tool_asks(self):
        tool = _tool("create_watchlist", ToolClassification.WRITE)
        decision = resolve(tool, {}, config={})
        assert isinstance(decision, Ask)

    def test_destructive_tool_asks(self):
        tool = _tool("delete_watchlist", ToolClassification.DESTRUCTIVE)
        decision = resolve(tool, {}, config={})
        assert isinstance(decision, Ask)

    def test_propose_action_allowed(self):
        """propose_action is WRITE but auto-allowed (it creates a proposal, not a mutation)."""
        tool = _tool("propose_action", ToolClassification.WRITE)
        decision = resolve(tool, {}, config={})
        assert isinstance(decision, Allow)


class TestConfigRules:
    """Config-based allow/deny overrides."""

    def test_config_allow_overrides_write(self):
        tool = _tool("create_watchlist", ToolClassification.WRITE)
        config = {"permissions": {"allow": ["create_watchlist"]}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Allow)
        assert "config" in decision.source

    def test_config_deny_overrides_read(self):
        tool = _tool("get_quote", ToolClassification.READ)
        config = {"permissions": {"deny": ["get_quote"]}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Deny)
        assert "config" in decision.source

    def test_deny_wins_over_allow(self):
        """If a tool appears in both allow and deny, deny wins."""
        tool = _tool("create_watchlist", ToolClassification.WRITE)
        config = {"permissions": {"allow": ["create_watchlist"], "deny": ["create_watchlist"]}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Deny)

    def test_wildcard_deny(self):
        tool = _tool("anything", ToolClassification.READ)
        config = {"permissions": {"deny": ["*"]}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Deny)

    def test_wildcard_allow(self):
        tool = _tool("create_watchlist", ToolClassification.WRITE)
        config = {"permissions": {"allow": ["*"]}}
        decision = resolve(tool, {}, config=config)
        assert isinstance(decision, Allow)
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_permissions.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.lib.agent.permissions'`

**Step 3: Write minimal implementation**

```python
# backend/app/lib/agent/permissions.py
"""Typed permission pipeline (IP10 / P3).

Resolves a Decision for every tool invocation. Rules:
1. Config deny list (wins over everything)
2. Config allow list (overrides classification default)
3. Classification-based default (READ → Allow, WRITE/DESTRUCTIVE → Ask)

The `propose_action` tool is always auto-allowed — it creates a proposal,
not a mutation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatch

from app.lib.agent.tool_protocol import Tool, ToolClassification


# ---------------------------------------------------------------------------
# Decision types
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Allow:
    source: str = "default"

    @property
    def is_allowed(self) -> bool:
        return True


@dataclass(frozen=True)
class Deny:
    source: str = "default"
    message: str = ""

    @property
    def is_allowed(self) -> bool:
        return False


@dataclass(frozen=True)
class Ask:
    """Tool requires user confirmation (pending action flow)."""
    source: str = "classification"

    @property
    def is_allowed(self) -> bool:
        return False


Decision = Allow | Deny | Ask


# ---------------------------------------------------------------------------
# Resolver
# ---------------------------------------------------------------------------

# Tools that are WRITE-classified but semantically safe (they create
# proposals, not mutations).
_AUTO_ALLOW_WRITES: frozenset[str] = frozenset({"propose_action"})


def resolve(tool: Tool, tool_input: dict, *, config: dict) -> Decision:
    """Resolve a permission decision for a tool invocation.

    Args:
        tool: The Tool being invoked.
        tool_input: The parsed input dict for the tool call.
        config: User config dict (from ~/.nirvana/config.json or test override).
              Expected shape: ``{"permissions": {"allow": [...], "deny": [...]}}``.

    Returns:
        Allow, Deny, or Ask.
    """
    perms = config.get("permissions", {})
    deny_patterns: list[str] = perms.get("deny", [])
    allow_patterns: list[str] = perms.get("allow", [])

    # 1. Deny list takes precedence
    if _matches(tool.name, deny_patterns):
        return Deny(source="config:deny", message=f"Tool '{tool.name}' is denied by config")

    # 2. Allow list overrides classification default
    if _matches(tool.name, allow_patterns):
        return Allow(source="config:allow")

    # 3. Classification-based default
    if tool.name in _AUTO_ALLOW_WRITES:
        return Allow(source="auto_allow")

    if tool.classification == ToolClassification.READ:
        return Allow(source="classification:read")

    return Ask(source="classification:write")


def _matches(name: str, patterns: list[str]) -> bool:
    return any(fnmatch(name, p) for p in patterns)
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_permissions.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/permissions.py backend/tests/test_permissions.py
git commit -m "feat(agent): add typed permission pipeline with Decision union (IP10)"
```

---

## Task 2: StateLog Model + Record Function

**Files:**
- Create: `backend/app/models/state_log.py`
- Create: `backend/app/lib/agent/state_log.py`
- Modify: `backend/app/models/__init__.py` — add StateLog import
- Modify: `backend/app/database.py:39-44` — add StateLog to init_db imports
- Test: `backend/tests/test_state_log.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_state_log.py
"""Tests for append-only state log (IP15 / F-C1)."""
import json
import pytest
from datetime import datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.agent.state_log import record, get_log_entries


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


class TestRecord:
    def test_record_creates_entry(self, db):
        entry = record(
            db,
            user_id=1,
            conversation_id=10,
            action_type="add_to_watchlist",
            before_snapshot=None,
            after_snapshot={"watchlist_id": 1, "symbol": "AAPL"},
            pending_action_id=42,
            source="action_executor",
        )
        assert entry.id is not None
        assert entry.user_id == 1
        assert entry.action_type == "add_to_watchlist"
        assert entry.after_json == {"watchlist_id": 1, "symbol": "AAPL"}
        assert entry.pending_action_id == 42
        assert entry.source == "action_executor"
        assert isinstance(entry.applied_at, datetime)

    def test_record_with_before_snapshot(self, db):
        entry = record(
            db,
            user_id=1,
            conversation_id=10,
            action_type="remove_from_watchlist",
            before_snapshot={"symbol": "AAPL", "watchlist_id": 1},
            after_snapshot=None,
            source="harness",
        )
        assert entry.before_json == {"symbol": "AAPL", "watchlist_id": 1}
        assert entry.after_json is None


class TestGetLogEntries:
    def test_returns_entries_for_user(self, db):
        record(db, user_id=1, conversation_id=10, action_type="a",
               before_snapshot=None, after_snapshot={"x": 1}, source="test")
        record(db, user_id=1, conversation_id=10, action_type="b",
               before_snapshot=None, after_snapshot={"x": 2}, source="test")
        record(db, user_id=2, conversation_id=20, action_type="c",
               before_snapshot=None, after_snapshot={"x": 3}, source="test")

        entries = get_log_entries(db, user_id=1)
        assert len(entries) == 2

    def test_entries_ordered_by_applied_at(self, db):
        record(db, user_id=1, conversation_id=10, action_type="first",
               before_snapshot=None, after_snapshot={}, source="test")
        record(db, user_id=1, conversation_id=10, action_type="second",
               before_snapshot=None, after_snapshot={}, source="test")
        entries = get_log_entries(db, user_id=1)
        assert entries[0].action_type == "first"
        assert entries[1].action_type == "second"

    def test_filter_by_conversation(self, db):
        record(db, user_id=1, conversation_id=10, action_type="a",
               before_snapshot=None, after_snapshot={}, source="test")
        record(db, user_id=1, conversation_id=20, action_type="b",
               before_snapshot=None, after_snapshot={}, source="test")

        entries = get_log_entries(db, user_id=1, conversation_id=10)
        assert len(entries) == 1
        assert entries[0].action_type == "a"
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_state_log.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Create the StateLog model**

```python
# backend/app/models/state_log.py
"""Append-only state log for dashboard mutations (IP15 / F-C1).

Every write to a dashboard table (watchlists, watchlist_items,
portfolio_positions, etc.) gets an immutable log entry recording
before/after snapshots, the originating conversation, and the
pending_action_id if approval-gated.
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON

from app.database import Base


class StateLog(Base):
    __tablename__ = "state_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    conversation_id = Column(Integer, nullable=True, index=True)
    action_type = Column(String(80), nullable=False)
    before_json = Column(JSON, nullable=True)
    after_json = Column(JSON, nullable=True)
    applied_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    pending_action_id = Column(Integer, nullable=True)
    source = Column(String(40), nullable=False, default="harness")

    def __repr__(self):
        return f"<StateLog(id={self.id}, action={self.action_type}, at={self.applied_at})>"
```

**Step 4: Create the state_log library**

```python
# backend/app/lib/agent/state_log.py
"""Append-only state log writer (IP15 / F-C1).

Single choke-point for recording dashboard mutations.
"""
from __future__ import annotations

from typing import Any
from sqlalchemy.orm import Session

from app.models.state_log import StateLog


def record(
    db: Session,
    *,
    user_id: int,
    conversation_id: int | None,
    action_type: str,
    before_snapshot: Any,
    after_snapshot: Any,
    pending_action_id: int | None = None,
    source: str = "harness",
) -> StateLog:
    """Write an immutable state-log entry and return it.

    This is the ONLY function that should create StateLog rows.
    """
    entry = StateLog(
        user_id=user_id,
        conversation_id=conversation_id,
        action_type=action_type,
        before_json=before_snapshot,
        after_json=after_snapshot,
        pending_action_id=pending_action_id,
        source=source,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def get_log_entries(
    db: Session,
    *,
    user_id: int,
    conversation_id: int | None = None,
) -> list[StateLog]:
    """Retrieve state-log entries, ordered chronologically."""
    query = db.query(StateLog).filter(StateLog.user_id == user_id)
    if conversation_id is not None:
        query = query.filter(StateLog.conversation_id == conversation_id)
    return query.order_by(StateLog.applied_at.asc()).all()
```

**Step 5: Update models/__init__.py**

Add to imports:
```python
from app.models.state_log import StateLog
```
Add `"StateLog"` to the `__all__` list.

**Step 6: Update database.py init_db**

Add `StateLog` to the import list inside `init_db()`:
```python
from app.models import (
    User, Watchlist, WatchlistItem, Conversation,
    Message, MemoryFact, PendingAction, Skill, EtfCustomSymbol,
    PortfolioPosition, StateLog,
)
```

**Step 7: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_state_log.py -v`
Expected: all PASS

**Step 8: Commit**

```bash
git add backend/app/models/state_log.py backend/app/lib/agent/state_log.py \
  backend/app/models/__init__.py backend/app/database.py \
  backend/tests/test_state_log.py
git commit -m "feat(agent): add append-only StateLog model and record function (IP15)"
```

---

## Task 3: Wire Permission Pipeline into Harness

**Files:**
- Modify: `backend/app/lib/agent/harness.py:264-388` — replace inline permission check with `permissions.resolve()`
- Modify: `backend/app/lib/agent/config.py` — add `permissions_config` field
- Modify: `backend/tests/test_write_tool_confirmation.py` — update to assert `permission_decision` events
- Test: (existing tests should still pass + new assertions)

**Step 1: Add `permissions_config` to HarnessConfig**

In `backend/app/lib/agent/config.py`, add one field:

```python
    permissions_config: dict = field(default_factory=dict)
    """User permission rules from ~/.nirvana/config.json."""
```

This requires adding `from dataclasses import dataclass, field` (add `field` to import).

**Step 2: Write a new test for permission_decision events**

Add to `backend/tests/test_write_tool_confirmation.py`:

```python
@pytest.mark.asyncio
async def test_permission_decision_event_emitted_for_read():
    """Every tool invocation should emit a permission_decision event."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import HarnessConfig

    call_count = 0

    async def fake_acompletion_multi(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function = MagicMock()
            tc.function.name = "get_quote"
            tc.function.arguments = json.dumps({"symbol": "AAPL"})

            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")
            return _gen()
        else:
            async def _gen():
                yield _make_chunk(content="Done.")
                yield _make_chunk(finish_reason="stop")
            return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    registry = ToolRegistry()

    async def mock_handler(input, ctx):
        return ToolResult(output={"price": 150})

    registry.register(Tool(
        name="get_quote", description="Get quote", input_schema={},
        classification=ToolClassification.READ, handler=mock_handler,
    ))

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)

    with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion_multi):
        with patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 1
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.registry = registry
            agent.tool_context = ctx
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig()

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quote AAPL"}]
            ):
                events.append(event)

    perm_events = [e for e in events if e["type"] == "permission_decision"]
    assert len(perm_events) == 1
    assert perm_events[0]["tool"] == "get_quote"
    assert perm_events[0]["decision"] == "allow"


@pytest.mark.asyncio
async def test_config_deny_blocks_tool():
    """A tool on the deny list should not execute."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import HarnessConfig

    call_count = 0

    async def fake_acompletion_multi(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function = MagicMock()
            tc.function.name = "get_quote"
            tc.function.arguments = json.dumps({"symbol": "AAPL"})

            async def _gen():
                yield _make_chunk(tool_calls=[tc])
                yield _make_chunk(finish_reason="tool_calls")
            return _gen()
        else:
            async def _gen():
                yield _make_chunk(content="I can't look that up right now.")
                yield _make_chunk(finish_reason="stop")
            return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    registry = ToolRegistry()
    handler_called = False

    async def mock_handler(input, ctx):
        nonlocal handler_called
        handler_called = True
        return ToolResult(output={"price": 150})

    registry.register(Tool(
        name="get_quote", description="Get quote", input_schema={},
        classification=ToolClassification.READ, handler=mock_handler,
    ))

    ctx = ToolContext(db=db, user_id=1, conversation_id=1)

    with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion_multi):
        with patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 1
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.registry = registry
            agent.tool_context = ctx
            agent.skill_manager = MagicMock()
            agent.config = HarnessConfig(
                permissions_config={"permissions": {"deny": ["get_quote"]}}
            )

            events = []
            async for event in agent.stream_response(
                [{"role": "user", "content": "quote AAPL"}]
            ):
                events.append(event)

    perm_events = [e for e in events if e["type"] == "permission_decision"]
    assert len(perm_events) == 1
    assert perm_events[0]["decision"] == "deny"
    assert not handler_called
```

**Step 3: Run tests to verify the new ones fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_write_tool_confirmation.py -v`
Expected: new tests FAIL (no `permission_decision` events emitted yet)

**Step 4: Update harness.py to use permissions.resolve()**

Replace the tool-execution block in `harness.py` (lines 301-352, the `tool = self.registry.get(tool_name) ... ` section) with:

```python
                tool = self.registry.get(tool_name)
                if tool is None:
                    result = json.dumps({"error": f"Unknown tool: {tool_name}"})
                    tool_breaker.record_failure()
                    yield {
                        "type": "permission_decision",
                        "tool": tool_name,
                        "decision": "deny",
                        "source": "unknown_tool",
                    }
                else:
                    # Permission pipeline (IP10 / P3)
                    from app.lib.agent.permissions import resolve as resolve_permission, Allow, Ask, Deny
                    decision = resolve_permission(tool, tool_input, config=self.config.permissions_config)

                    yield {
                        "type": "permission_decision",
                        "tool": tool_name,
                        "decision": "allow" if isinstance(decision, Allow) else ("ask" if isinstance(decision, Ask) else "deny"),
                        "source": decision.source,
                    }

                    if isinstance(decision, Deny):
                        result = json.dumps({"error": f"Tool denied: {decision.message}"})
                    elif isinstance(decision, Ask):
                        # Route through pending-action confirmation
                        from app.models.pending_action import PendingAction
                        try:
                            action = PendingAction(
                                user_id=self.tool_context.user_id,
                                conversation_id=self.tool_context.conversation_id,
                                action_type=tool_name,
                                action_payload={"tool_input": tool_input},
                                status="pending",
                            )
                            self.tool_context.db.add(action)
                            self.tool_context.db.commit()
                            self.tool_context.db.refresh(action)

                            yield {
                                "type": "action_proposed",
                                "action_id": action.id,
                                "action_type": tool_name,
                                "description": f"Agent wants to: {tool_name} with {json.dumps(tool_input)}",
                            }
                            result = json.dumps({
                                "status": "pending_confirmation",
                                "message": f"Action proposed (ID: {action.id}). Waiting for user confirmation.",
                            })
                            tool_breaker.record_success()
                        except Exception as tool_err:
                            tool_breaker.record_failure()
                            result = json.dumps({"error": str(tool_err)})
                            logger.warning(
                                "Failed to propose action for %s: %s", tool_name, tool_err,
                                extra=self._log_extra(iteration),
                            )
                    else:
                        # Allow — execute immediately
                        try:
                            if tool_name == "propose_action" and self.conversation_id:
                                tool_input["_conversation_id"] = self.conversation_id
                            result_obj = await tool.handler(tool_input, self.tool_context)
                            result = str(result_obj)
                            tool_breaker.record_success()
                        except Exception as tool_err:
                            tool_breaker.record_failure()
                            result = json.dumps({"error": str(tool_err)})
                            logger.warning(
                                "Tool %s failed: %s", tool_name, tool_err,
                                extra=self._log_extra(iteration),
                            )
```

**Step 5: Update HarnessConfig to add field import**

In `backend/app/lib/agent/config.py`, change:
```python
from dataclasses import dataclass
```
to:
```python
from dataclasses import dataclass, field
```

And add the field to `HarnessConfig`:
```python
    permissions_config: dict = field(default_factory=dict)
    """User permission rules from ~/.nirvana/config.json."""
```

**Step 6: Run ALL tests**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_permissions.py tests/test_tool_registry.py tests/test_harness_litellm.py tests/test_write_tool_confirmation.py -v`
Expected: all PASS (including existing tests — behavior preserved for READ/WRITE/DESTRUCTIVE)

**Step 7: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/app/lib/agent/config.py \
  backend/tests/test_write_tool_confirmation.py
git commit -m "feat(agent): wire permission pipeline into harness with decision events (IP10/P12)"
```

---

## Task 4: Wire StateLog into ActionExecutor

**Files:**
- Modify: `backend/app/services/action_executor.py:37-47,117-148` — call `state_log.record()` after every successful execution
- Test: `backend/tests/test_action_executor_logging.py`

**Step 1: Write failing tests**

```python
# backend/tests/test_action_executor_logging.py
"""Tests for state-log integration in ActionExecutor."""
import pytest
from datetime import datetime
from unittest.mock import MagicMock, AsyncMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.state_log import StateLog
from app.models.pending_action import PendingAction
from app.models.user import User
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem
from app.services.action_executor import ActionExecutor


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    # Create a test user
    user = User(id=1, email="test@test.com", hashed_password="x")
    session.add(user)
    session.commit()
    yield session
    session.close()


class TestActionExecutorLogging:
    def test_add_to_watchlist_creates_state_log(self, db):
        """Executing add_to_watchlist should create a state_log entry."""
        # Create a watchlist
        wl = Watchlist(name="Test", user_id=1)
        db.add(wl)
        db.commit()
        db.refresh(wl)

        # Create pending action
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
        import asyncio
        result = asyncio.get_event_loop().run_until_complete(executor.execute(action.id))

        assert result.get("success") is True

        # Verify state_log entry
        logs = db.query(StateLog).filter(StateLog.user_id == 1).all()
        assert len(logs) == 1
        assert logs[0].action_type == "add_to_watchlist"
        assert logs[0].pending_action_id == action.id
        assert logs[0].source == "action_executor"
        assert logs[0].after_json is not None

    def test_rejected_action_does_not_log(self, db):
        """Rejecting an action should NOT create a state_log entry."""
        action = PendingAction(
            user_id=1,
            conversation_id=1,
            action_type="create_watchlist",
            action_payload={"name": "Test"},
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
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_action_executor_logging.py -v`
Expected: FAIL — no state_log entries created

**Step 3: Update ActionExecutor to log through state_log**

In `backend/app/services/action_executor.py`, modify the `execute` method. After `result = handler(action.action_payload)` (line 37) and before marking status as "executed", add:

```python
            from app.lib.agent.state_log import record as log_record
            log_record(
                self.db,
                user_id=self.user_id,
                conversation_id=action.conversation_id,
                action_type=action.action_type,
                before_snapshot=None,
                after_snapshot=result,
                pending_action_id=action.id,
                source="action_executor",
            )
```

Similarly, in `_execute_tool_action` after `result = await tool.handler(tool_input, ctx)` (line 138), add the same logging before marking status:

```python
            from app.lib.agent.state_log import record as log_record
            log_record(
                self.db,
                user_id=self.user_id,
                conversation_id=action.conversation_id,
                action_type=action.action_type,
                before_snapshot=None,
                after_snapshot=str(result),
                pending_action_id=action.id,
                source="action_executor",
            )
```

**Step 4: Run tests**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_action_executor_logging.py tests/test_state_log.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/services/action_executor.py \
  backend/tests/test_action_executor_logging.py
git commit -m "feat(agent): wire state_log into ActionExecutor for mutation audit trail (F-C1)"
```

---

## Task 5: Load Permission Config from ~/.nirvana/config.json

**Files:**
- Modify: `backend/app/lib/agent/harness.py:48-60` — read permissions from config_manager in `__init__`
- Test: `backend/tests/test_harness_litellm.py` — add test for config loading

**Step 1: Write a failing test**

Add to `backend/tests/test_harness_litellm.py`:

```python
def test_harness_loads_permissions_from_config():
    """InvestmentAgent should load permissions_config from config_manager."""
    from app.lib.agent.harness import InvestmentAgent
    from app.lib.agent.config import HarnessConfig

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    fake_config = {"permissions": {"deny": ["get_quote"]}}

    with patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
        with patch("app.lib.agent.config_manager.get_all", return_value=fake_config):
            agent = InvestmentAgent(user_id=1, db=db)

    assert agent.config.permissions_config == fake_config
```

**Step 2: Run to verify failure**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_litellm.py::test_harness_loads_permissions_from_config -v`
Expected: FAIL

**Step 3: Update InvestmentAgent.__init__ to load config**

In `backend/app/lib/agent/harness.py`, in `__init__`, after `self.config = config or DEFAULT_HARNESS_CONFIG`, add:

```python
        # Load user permission config from ~/.nirvana/config.json
        if not self.config.permissions_config:
            try:
                from app.lib.config_manager import config_manager
                user_config = config_manager.get_all()
                if user_config.get("permissions"):
                    # Replace config with updated permissions
                    from dataclasses import replace
                    self.config = replace(self.config, permissions_config=user_config)
            except Exception:
                pass  # Config unavailable — use defaults
```

Wait — `HarnessConfig` is `frozen=True`. We need to handle this differently. The `replace()` function works with frozen dataclasses. But `HarnessConfig` currently uses `frozen=True`. Let me check... yes, `replace()` works with frozen dataclasses — it creates a new instance. Good.

**Step 4: Run all tests**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_litellm.py tests/test_write_tool_confirmation.py tests/test_permissions.py tests/test_state_log.py tests/test_tool_registry.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/tests/test_harness_litellm.py
git commit -m "feat(agent): load permission config from ~/.nirvana/config.json on init"
```

---

## Task 6: Run Full Test Suite + Update Plan Status

**Step 1: Run all agent tests**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/ -v`
Expected: all PASS

**Step 2: Update plan status**

In `docs/plans/2026-04-17-agentic-harness-primitive-adoption.md`, update the Phase 1 row in the status table:

```
| 1 — Audit & Safety Floor | Complete (2026-04-18) | — | — | `state_log` replay passes; permission pipeline typed |
```

**Step 3: Commit**

```bash
git add docs/plans/2026-04-17-agentic-harness-primitive-adoption.md
git commit -m "docs: mark Phase 1 complete in adoption plan"
```

---

## Verification Checklist (from the plan)

After all tasks, confirm these invariants hold:

- [ ] Every write-tool execution path touches `state_log.record()` (via ActionExecutor)
- [ ] Every tool invocation emits a `permission_decision` event in the stream (P12 invariant)
- [ ] Config-level `deny` blocks a tool even when classification says Allow
- [ ] Deny wins over Allow when both are configured
- [ ] Existing tests (13 from Phase 0) still pass without modification
- [ ] `propose_action` is auto-allowed (it creates proposals, not mutations)
