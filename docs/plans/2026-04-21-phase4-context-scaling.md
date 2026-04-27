# Phase 4: Context Scaling — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Long research conversations survive without context overflow or prompt-cache busting, by splitting the system prompt into stable/dynamic layers and adding a session-memory tier with LLM compaction.

**Architecture:** The monolithic `build_system_prompt()` is split into three layers: `system_layer()` (stable — tool docs, policies), `session_layer()` (per-session — memory facts, skills, session summary), and `turn_layer()` (per-turn — data freshness context). The harness concatenates them and only rebuilds the session/turn layers between iterations, keeping the system layer cache-hot. A new `session_memory` JSON column on `Conversation` stores an end-of-turn summary extracted by Haiku. When the token budget is tight, `compact_session_memory()` summarizes older tool results into the session memory, and `compact_turn_context()` aggressively trims the turn layer.

**Tech Stack:** Python 3.11, SQLAlchemy (SQLite), LiteLLM (Haiku 4.5 for extraction), pytest + pytest-asyncio

**Test runner:** `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest` (run from `backend/` directory)

---

## Task 1: Split System Prompt into Layers

**Files:**
- Modify: `backend/app/lib/agent/prompts.py` — refactor `build_system_prompt` into `system_layer()`, `session_layer()`, `turn_layer()`
- Test: `backend/tests/test_prompt_layers.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_prompt_layers.py
"""Tests for layered prompt architecture (F-M3)."""
import pytest

from app.lib.agent.prompts import system_layer, session_layer, turn_layer, build_system_prompt


class TestSystemLayer:
    def test_contains_tool_descriptions(self):
        prompt = system_layer()
        assert "get_quote" in prompt
        assert "get_watchlists" in prompt

    def test_contains_policies(self):
        prompt = system_layer()
        assert "Tool Usage Policy" in prompt
        assert "Data Freshness" in prompt

    def test_stable_across_calls(self):
        """System layer should return identical content on repeated calls."""
        a = system_layer()
        b = system_layer()
        assert a == b

    def test_no_memory_facts(self):
        """System layer must NOT contain user-specific memory."""
        prompt = system_layer()
        assert "Remembered Facts" not in prompt

    def test_no_date(self):
        """Date is session-scoped, not system-scoped."""
        prompt = system_layer()
        assert "Current date" not in prompt


class TestSessionLayer:
    def test_contains_date(self):
        prompt = session_layer()
        assert "Current date" in prompt

    def test_contains_memory_when_provided(self):
        facts = [{"type": "preference", "content": "Prefers tech stocks"}]
        prompt = session_layer(memory_facts=facts)
        assert "Prefers tech stocks" in prompt

    def test_empty_without_memory(self):
        prompt = session_layer()
        assert "Remembered Facts" not in prompt

    def test_contains_skills_when_provided(self):
        skills = [{"name": "research", "description": "Deep research"}]
        prompt = session_layer(available_skills=skills)
        assert "research" in prompt

    def test_contains_session_summary_when_provided(self):
        prompt = session_layer(session_summary="User asked about AAPL earnings")
        assert "AAPL earnings" in prompt


class TestTurnLayer:
    def test_empty_by_default(self):
        prompt = turn_layer()
        assert prompt == ""

    def test_contains_context_notes(self):
        prompt = turn_layer(context_notes="Stale data warning for TSLA")
        assert "TSLA" in prompt


class TestBuildSystemPromptBackcompat:
    def test_build_system_prompt_still_works(self):
        """build_system_prompt must still return a complete prompt for backward compat."""
        prompt = build_system_prompt()
        assert "get_quote" in prompt
        assert "Tool Usage Policy" in prompt

    def test_build_system_prompt_includes_memory(self):
        facts = [{"type": "preference", "content": "Likes dividends"}]
        prompt = build_system_prompt(memory_facts=facts)
        assert "Likes dividends" in prompt
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_prompt_layers.py -v`
Expected: FAIL — `ImportError: cannot import name 'system_layer'`

**Step 3: Refactor prompts.py**

Keep the existing `build_system_prompt()` as a backward-compat wrapper. Extract three new functions:

```python
def system_layer() -> str:
    """Stable system prompt layer — tool descriptions, policies, guidelines.

    This layer is identical across turns and sessions, maximizing prompt-cache
    hit rate. Do NOT put dates, memory facts, or session-specific data here.
    """
    tool_sections = []
    for tool_name, prose in TOOL_PROSE.items():
        tool_sections.append(f"### {tool_name}\n\n{prose}")
    tools_section = "\n\n".join(tool_sections)

    return f"""You are Nirvana, an AI investment research assistant with access to research tools.

## Available Tools

{tools_section}

## Tool Usage Policy

- Only use tools when the query requires external data.
- For real-time quotes, use get_quote once per symbol per query.
- For cross-symbol analysis on cached data, use query_market_data.
- Do not repeat a tool call with identical inputs — the result will be the same.
- When you have gathered sufficient data to answer the query, write your answer directly without calling more tools.

## Heartbeat

You have a periodic monitoring checklist stored in ~/.nirvana/HEARTBEAT.md.
Users can ask you to view or update their heartbeat checklist using the `heartbeat` tool.
Example: "watch AAPL for me", "what's my heartbeat doing?", "add TSLA to my watchlist scan".

## Actions (Require User Confirmation)

- Use propose_action to suggest: create_alert, add_to_watchlist, remove_stock.
- Always explain what the action will do before proposing it.
- The user must approve before any action executes.

## Write Tool Behavior

When you call a tool that modifies user data (create_watchlist, add_to_watchlist,
delete_watchlist, remove_from_watchlist, add_etf_symbol, remove_etf_symbol,
create_monitor, export_report, heartbeat update), the action is automatically
proposed for user confirmation. You do not need to call propose_action separately.

Explain what you intend to do before calling the write tool. The user will see
a confirmation prompt and can approve or reject the action.

## Component Context

When the user sends component data (charts, stock rows, watchlist views),
analyze both the structured data AND any visual screenshot if provided.
Reference specific data points in your analysis.

## Data Freshness

Market data tools return results wrapped in an envelope:
```json
{{"data": {{...}}, "meta": {{"symbol": "AAPL", "as_of": "...", "source": "fmp", "ttl_seconds": 900, "is_stale": false}}}}
```

- Always check `meta.is_stale` before reasoning about market data.
- When `meta.is_stale` is `true`, warn the user that the data may be outdated and confirm before recommending any portfolio action or mutation.
- Reference `meta.as_of` when citing prices so the user knows the data timestamp.
- Do not make investment-related recommendations based on stale data without explicit user acknowledgment.

## Guidelines

- Be concise but insightful.
- Cite specific numbers from tool results.
- Never give specific buy/sell recommendations.
- Acknowledge uncertainty; remind users to do their own research."""


def session_layer(
    memory_facts: list[dict] | None = None,
    available_skills: list[dict] | None = None,
    session_summary: str | None = None,
) -> str:
    """Per-session prompt layer — date, memory, skills, session summary.

    Rebuilt when the session starts or when memory/skills change.
    """
    from datetime import date
    today = date.today().strftime("%B %d, %Y")
    parts = [f"Current date: {today}"]

    if available_skills:
        skill_lines = [f"- **{s['name']}**: {s['description']}" for s in available_skills]
        parts.append(
            "\n## Available Skills\n\n"
            + "\n".join(skill_lines)
            + "\n\n## Skill Usage Policy\n\n"
            "- When a user's request matches a skill's description, invoke the `skill` tool "
            "immediately as your first action.\n"
            "- Do not invoke a skill that has already been invoked for the current query.\n"
            "- After receiving skill content, follow its instructions exactly."
        )

    if memory_facts:
        facts_text = "\n".join(f"- [{fact['type']}] {fact['content']}" for fact in memory_facts)
        parts.append(
            "\n## Remembered Facts About This User\n\n"
            + facts_text
            + "\n\nUse these facts to personalize your responses."
        )

    if session_summary:
        parts.append(f"\n## Session Context\n\n{session_summary}")

    return "\n".join(parts)


def turn_layer(context_notes: str | None = None) -> str:
    """Per-turn prompt layer — ephemeral context that changes every iteration."""
    if not context_notes:
        return ""
    return f"\n## Turn Context\n\n{context_notes}"


def build_system_prompt(
    memory_facts: list[dict] | None = None,
    available_skills: list[dict] | None = None,
) -> str:
    """Build the full agent system prompt (backward-compat wrapper).

    Concatenates system_layer + session_layer for callers that don't use
    the layered API yet.
    """
    return system_layer() + "\n\n" + session_layer(memory_facts, available_skills)
```

Remove the old inline implementation of `build_system_prompt` (the f-string), keeping the `TOOL_PROSE` dict and the `build_iteration_prompt` function unchanged.

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_prompt_layers.py tests/test_prompts_staleness.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/prompts.py backend/tests/test_prompt_layers.py
git commit -m "feat(agent): split system prompt into system/session/turn layers (F-M3)"
```

---

## Task 2: Wire Layered Prompts into Harness

**Files:**
- Modify: `backend/app/lib/agent/harness.py:15,86,138` — use layered prompt assembly
- Test: `backend/tests/test_harness_layered_prompt.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_harness_layered_prompt.py
"""Tests for layered prompt usage in harness (F-M3)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.config import HarnessConfig


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    chunk._hidden_params = None
    return chunk


class TestHarnessLayeredPrompt:
    @pytest.mark.asyncio
    async def test_system_layer_is_stable_across_iterations(self):
        """The system_layer portion should be identical across API calls."""
        from app.lib.agent.harness import InvestmentAgent

        captured_messages = []
        call_count = 0

        async def fake_acompletion(**kwargs):
            nonlocal call_count
            call_count += 1
            captured_messages.append(kwargs.get("messages", []))
            if call_count == 1:
                tc = MagicMock()
                tc.index = 0
                tc.id = "c0"
                tc.function = MagicMock()
                tc.function.name = "get_quote"
                tc.function.arguments = json.dumps({"symbol": "AAPL"})
                async def _gen():
                    yield _make_chunk(tool_calls=[tc])
                    yield _make_chunk(finish_reason="tool_calls")
                return _gen()
            else:
                async def _gen():
                    yield _make_chunk(content="Done")
                    yield _make_chunk(finish_reason="stop")
                return _gen()

        async def mock_read(input, ctx):
            return ToolResult(output={"price": 150})

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        registry = ToolRegistry()
        registry.register(Tool(
            name="get_quote", description="", input_schema={"type": "object", "properties": {"symbol": {"type": "string"}}},
            classification=ToolClassification.READ, handler=mock_read,
        ))
        registry.freeze()

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.skill_manager = MagicMock()
            agent.skill_manager.get_skills_for_prompt.return_value = []
            agent.config = HarnessConfig()
            agent.registry = registry
            agent.tool_context = ToolContext(db=db, user_id=1)

            # Build prompt layers like the real __init__ does
            from app.lib.agent.prompts import system_layer, session_layer
            agent._system_layer = system_layer()
            agent._session_layer = session_layer()
            agent.system_prompt = agent._system_layer + "\n\n" + agent._session_layer

            async for _ in agent.stream_response([{"role": "user", "content": "quote AAPL"}]):
                pass

        # Both calls should have the same system message
        assert len(captured_messages) == 2
        sys1 = captured_messages[0][0]["content"]
        sys2 = captured_messages[1][0]["content"]
        # System layer portion should be identical (starts with "You are Nirvana")
        assert sys1.startswith("You are Nirvana")
        assert sys2.startswith("You are Nirvana")
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_layered_prompt.py -v`
Expected: FAIL — agent doesn't have `_system_layer` / `_session_layer` attributes

**Step 3: Update harness to use layered prompts**

In `harness.py`, change the import (line 15):
```python
from app.lib.agent.prompts import system_layer, session_layer, build_iteration_prompt
```

In `__init__` (around line 83-86), replace:
```python
        self.system_prompt = build_system_prompt(memory_facts, available_skills)
```
With:
```python
        self._system_layer = system_layer()
        self._session_layer = session_layer(memory_facts, available_skills)
        self.system_prompt = self._system_layer + "\n\n" + self._session_layer
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_layered_prompt.py tests/test_harness_litellm.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/tests/test_harness_layered_prompt.py
git commit -m "feat(agent): wire layered prompt assembly into harness (F-M3)"
```

---

## Task 3: Session Memory Column on Conversation

**Files:**
- Modify: `backend/app/models/conversation.py` — add `session_memory` JSON column
- Modify: `backend/app/database.py` — ensure new column is in `init_db` create_all
- Test: `backend/tests/test_session_memory_model.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_session_memory_model.py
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
    u = User(email="test@test.com", username="test", hashed_password="x")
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
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_session_memory_model.py -v`
Expected: FAIL — `session_memory` column doesn't exist

**Step 3: Add session_memory column**

In `backend/app/models/conversation.py`, add the JSON import and column:

```python
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, JSON
```

Add after the `updated_at` column:

```python
    session_memory = Column(JSON, nullable=True, default=None)
    """End-of-turn session summary extracted by Haiku (F-M4).

    Structure: {"summary": str, "key_facts": [str], "updated_at": str}
    """
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_session_memory_model.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/models/conversation.py backend/tests/test_session_memory_model.py
git commit -m "feat(model): add session_memory JSON column to Conversation (F-M4)"
```

---

## Task 4: Session Memory Extractor

**Files:**
- Create: `backend/app/lib/agent/session_memory.py`
- Test: `backend/tests/test_session_memory_extractor.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_session_memory_extractor.py
"""Tests for session memory extractor (F-M4)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.session_memory import extract_session_summary, update_session_memory


class TestExtractSessionSummary:
    @pytest.mark.asyncio
    async def test_returns_summary_dict(self):
        """Extractor should return a dict with summary and key_facts."""
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = json.dumps({
            "summary": "User researched AAPL earnings and compared to MSFT",
            "key_facts": ["AAPL PE ratio is 28", "User prefers tech stocks"],
        })

        with patch("app.lib.agent.session_memory.litellm.acompletion", new_callable=AsyncMock, return_value=mock_response):
            result = await extract_session_summary(
                tool_results="get_quote(AAPL) -> price: 180\nget_quote(MSFT) -> price: 420",
                query="Compare AAPL and MSFT earnings",
            )

        assert "summary" in result
        assert "key_facts" in result
        assert isinstance(result["key_facts"], list)

    @pytest.mark.asyncio
    async def test_returns_empty_on_failure(self):
        with patch("app.lib.agent.session_memory.litellm.acompletion", new_callable=AsyncMock, side_effect=Exception("API down")):
            result = await extract_session_summary(
                tool_results="some data",
                query="test query",
            )
        assert result == {}

    @pytest.mark.asyncio
    async def test_returns_empty_on_invalid_json(self):
        mock_response = MagicMock()
        mock_response.choices = [MagicMock()]
        mock_response.choices[0].message.content = "not json at all"

        with patch("app.lib.agent.session_memory.litellm.acompletion", new_callable=AsyncMock, return_value=mock_response):
            result = await extract_session_summary(tool_results="data", query="q")
        assert result == {}


class TestUpdateSessionMemory:
    def test_stores_summary_on_conversation(self):
        db = MagicMock()
        conv = MagicMock()
        conv.session_memory = None
        db.query.return_value.filter.return_value.first.return_value = conv

        update_session_memory(
            db, conversation_id=1,
            summary={"summary": "User asked about AAPL", "key_facts": ["bullish"]},
        )

        assert conv.session_memory is not None
        assert conv.session_memory["summary"] == "User asked about AAPL"
        db.commit.assert_called_once()

    def test_merges_with_existing(self):
        db = MagicMock()
        conv = MagicMock()
        conv.session_memory = {
            "summary": "Old summary",
            "key_facts": ["fact1"],
        }
        db.query.return_value.filter.return_value.first.return_value = conv

        update_session_memory(
            db, conversation_id=1,
            summary={"summary": "New summary", "key_facts": ["fact2"]},
        )

        assert conv.session_memory["summary"] == "New summary"
        # Should keep old facts and add new ones
        assert "fact1" in conv.session_memory["key_facts"]
        assert "fact2" in conv.session_memory["key_facts"]

    def test_noop_when_no_conversation(self):
        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        # Should not raise
        update_session_memory(db, conversation_id=999, summary={"summary": "x"})
        db.commit.assert_not_called()
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_session_memory_extractor.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Write implementation**

```python
# backend/app/lib/agent/session_memory.py
"""Session memory extraction and persistence (F-M4).

At the end of each turn, Haiku extracts a compact summary of what happened
and what the user cares about. This summary is stored on the Conversation
and injected into the session_layer on subsequent turns.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import litellm

from app.lib.agent.models import MEMORY_EXTRACTION_MODEL

logger = logging.getLogger(__name__)

_EXTRACTION_PROMPT = """\
Summarize this agent turn for future context. Extract:
1. A 1-2 sentence summary of what happened.
2. Key facts learned (prices, ratios, user preferences expressed).

Return JSON: {"summary": "...", "key_facts": ["...", "..."]}
Only include genuinely useful facts. Return {} if nothing worth remembering."""


async def extract_session_summary(
    *,
    tool_results: str,
    query: str,
    api_key: str | None = None,
) -> dict:
    """Extract a session summary from the current turn using Haiku.

    Returns dict with "summary" and "key_facts", or {} on failure.
    """
    try:
        from app.config import settings
        key = api_key or settings.ANTHROPIC_API_KEY
        if not key:
            return {}

        response = await litellm.acompletion(
            model=MEMORY_EXTRACTION_MODEL,
            max_tokens=300,
            messages=[
                {"role": "system", "content": _EXTRACTION_PROMPT},
                {"role": "user", "content": f"Query: {query}\n\nTool results:\n{tool_results[:3000]}"},
            ],
            api_key=key,
            stream=False,
        )
        text = response.choices[0].message.content.strip()
        result = json.loads(text)
        if isinstance(result, dict) and "summary" in result:
            result["updated_at"] = datetime.now(timezone.utc).isoformat()
            return result
        return {}
    except (json.JSONDecodeError, Exception) as e:
        logger.debug("Session memory extraction failed: %s", e)
        return {}


def update_session_memory(
    db,
    *,
    conversation_id: int,
    summary: dict,
) -> None:
    """Persist a session summary to the Conversation model.

    Merges key_facts with any existing facts (deduped).
    """
    from app.models.conversation import Conversation
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        return

    existing = conv.session_memory or {}
    merged_facts = list(set(existing.get("key_facts", []) + summary.get("key_facts", [])))

    conv.session_memory = {
        "summary": summary.get("summary", existing.get("summary", "")),
        "key_facts": merged_facts,
        "updated_at": summary.get("updated_at", datetime.now(timezone.utc).isoformat()),
    }
    db.commit()
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_session_memory_extractor.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/session_memory.py backend/tests/test_session_memory_extractor.py
git commit -m "feat(agent): add session memory extractor using Haiku (F-M4)"
```

---

## Task 5: Wire Session Memory into Harness End-of-Turn

**Files:**
- Modify: `backend/app/lib/agent/harness.py` — call extract + update after "done" event
- Modify: `backend/app/lib/agent/config.py` — add `session_memory_enabled` knob
- Test: `backend/tests/test_harness_session_memory.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_harness_session_memory.py
"""Tests for session memory extraction in harness end-of-turn (F-M4)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.lib.agent.tool_protocol import ToolContext
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.config import HarnessConfig


def _make_chunk(content=None, tool_calls=None, finish_reason=None):
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    chunk.choices[0].delta.tool_calls = tool_calls
    chunk.choices[0].finish_reason = finish_reason
    chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5) if finish_reason else None
    chunk._hidden_params = None
    return chunk


class TestHarnessSessionMemory:
    @pytest.mark.asyncio
    async def test_extract_called_on_done_when_enabled(self):
        """When session_memory_enabled and conversation_id set, extraction should fire."""
        from app.lib.agent.harness import InvestmentAgent

        async def fake_acompletion(**kwargs):
            async def _gen():
                yield _make_chunk(content="Hello")
                yield _make_chunk(finish_reason="stop")
            return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        config = HarnessConfig(session_memory_enabled=True)

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]), \
             patch("app.lib.agent.session_memory.extract_session_summary", new_callable=AsyncMock, return_value={"summary": "test"}) as mock_extract, \
             patch("app.lib.agent.session_memory.update_session_memory") as mock_update:

            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 42
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.skill_manager = MagicMock()
            agent.config = config
            agent.registry = ToolRegistry()
            agent.registry.freeze()
            agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=42)

            from app.lib.agent.prompts import system_layer, session_layer
            agent._system_layer = system_layer()
            agent._session_layer = session_layer()
            agent.system_prompt = agent._system_layer + "\n\n" + agent._session_layer

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
                events.append(event)

        mock_extract.assert_called_once()
        mock_update.assert_called_once()

    @pytest.mark.asyncio
    async def test_extract_skipped_when_disabled(self):
        """When session_memory_enabled=False, no extraction."""
        from app.lib.agent.harness import InvestmentAgent

        async def fake_acompletion(**kwargs):
            async def _gen():
                yield _make_chunk(content="Hello")
                yield _make_chunk(finish_reason="stop")
            return _gen()

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        db.query.return_value.filter.return_value.first.return_value = None

        config = HarnessConfig(session_memory_enabled=False)

        with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion), \
             patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]), \
             patch("app.lib.agent.session_memory.extract_session_summary", new_callable=AsyncMock) as mock_extract:

            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = 42
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.skill_manager = MagicMock()
            agent.config = config
            agent.registry = ToolRegistry()
            agent.registry.freeze()
            agent.tool_context = ToolContext(db=db, user_id=1, conversation_id=42)

            from app.lib.agent.prompts import system_layer, session_layer
            agent._system_layer = system_layer()
            agent._session_layer = session_layer()
            agent.system_prompt = agent._system_layer + "\n\n" + agent._session_layer

            async for _ in agent.stream_response([{"role": "user", "content": "hi"}]):
                pass

        mock_extract.assert_not_called()
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_session_memory.py -v`
Expected: FAIL — `session_memory_enabled` not in HarnessConfig

**Step 3: Add config knob**

In `backend/app/lib/agent/config.py`, add after `read_concurrency`:

```python
    session_memory_enabled: bool = True
    """Enable end-of-turn session memory extraction (F-M4)."""
```

**Step 4: Add extraction call to harness**

In `harness.py`, in the `stream_response` method, find the block that yields the `"done"` event (around line 262-274). After the `yield {"type": "done", ...}` and before `return`, add:

```python
                # Extract session memory at end of turn (F-M4)
                if self.config.session_memory_enabled and self.conversation_id:
                    try:
                        from app.lib.agent.session_memory import extract_session_summary, update_session_memory
                        summary = await extract_session_summary(
                            tool_results=scratchpad.get_tool_results(),
                            query=query_text,
                        )
                        if summary:
                            update_session_memory(
                                self.tool_context.db,
                                conversation_id=self.conversation_id,
                                summary=summary,
                            )
                    except Exception as e:
                        logger.debug("Session memory extraction failed: %s", e)
```

**Step 5: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_session_memory.py tests/test_harness_litellm.py -v`
Expected: all PASS

**Step 6: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/app/lib/agent/config.py backend/tests/test_harness_session_memory.py
git commit -m "feat(agent): extract session memory at end-of-turn via Haiku (F-M4)"
```

---

## Task 6: Tier-2 Compaction — Session Memory Compactor

**Files:**
- Create: `backend/app/lib/agent/compaction.py`
- Test: `backend/tests/test_compaction.py`

**Step 1: Write the failing tests**

```python
# backend/tests/test_compaction.py
"""Tests for context compaction strategies (F-M2)."""
import pytest
from unittest.mock import MagicMock

from app.lib.agent.compaction import should_compact, compact_context


class TestShouldCompact:
    def test_under_threshold_no_compact(self):
        assert should_compact(token_count=50_000, threshold=100_000) is False

    def test_over_threshold_needs_compact(self):
        assert should_compact(token_count=110_000, threshold=100_000) is True

    def test_at_threshold_no_compact(self):
        assert should_compact(token_count=100_000, threshold=100_000) is False


class TestCompactContext:
    def test_tier1_clears_oldest_results(self):
        """Tier 1: clear oldest tool results from scratchpad."""
        scratchpad = MagicMock()
        scratchpad.clear_oldest_tool_results.return_value = 3

        result = compact_context(
            scratchpad=scratchpad,
            token_count=110_000,
            threshold=100_000,
            keep_tool_uses=5,
        )
        scratchpad.clear_oldest_tool_results.assert_called_once_with(5)
        assert result["tier"] == 1
        assert result["cleared"] == 3

    def test_tier2_aggressive_when_still_over(self):
        """Tier 2: if still over after tier 1, keep fewer results."""
        scratchpad = MagicMock()
        scratchpad.clear_oldest_tool_results.return_value = 0  # nothing left to clear

        result = compact_context(
            scratchpad=scratchpad,
            token_count=110_000,
            threshold=100_000,
            keep_tool_uses=5,
        )
        # Should try aggressive clear (keep only 2)
        assert scratchpad.clear_oldest_tool_results.call_count == 2
        assert result["tier"] == 2
```

**Step 2: Run tests to verify they fail**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_compaction.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Write implementation**

```python
# backend/app/lib/agent/compaction.py
"""Context compaction strategies (F-M2).

Tier 1: Clear oldest tool results from scratchpad (existing behavior).
Tier 2: Aggressive clear — keep only 2 most recent tool results.

These are invoked by the harness when token estimates exceed the budget.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_AGGRESSIVE_KEEP = 2


def should_compact(*, token_count: int, threshold: int) -> bool:
    """Return True if context compaction should fire."""
    return token_count > threshold


def compact_context(
    *,
    scratchpad,
    token_count: int,
    threshold: int,
    keep_tool_uses: int = 5,
) -> dict:
    """Run tiered compaction on the scratchpad.

    Returns a dict describing what happened: {"tier": int, "cleared": int}.
    """
    # Tier 1: standard clear
    cleared = scratchpad.clear_oldest_tool_results(keep_tool_uses)
    if cleared > 0:
        logger.debug("Tier-1 compaction: cleared %d tool results", cleared)
        return {"tier": 1, "cleared": cleared}

    # Tier 2: aggressive — keep only 2
    cleared = scratchpad.clear_oldest_tool_results(_AGGRESSIVE_KEEP)
    logger.debug("Tier-2 compaction: aggressive clear, kept %d", _AGGRESSIVE_KEEP)
    return {"tier": 2, "cleared": cleared}
```

**Step 4: Run tests to verify they pass**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_compaction.py -v`
Expected: all PASS

**Step 5: Commit**

```bash
git add backend/app/lib/agent/compaction.py backend/tests/test_compaction.py
git commit -m "feat(agent): add tiered context compaction module (F-M2)"
```

---

## Task 7: Wire Compaction into Harness

**Files:**
- Modify: `backend/app/lib/agent/harness.py` — replace inline compaction with `compact_context()`
- Test: existing harness tests should still pass

**Step 1: Update harness**

In `harness.py`, find the context threshold management block (around line 524-534):

```python
            if scratchpad.estimate_tokens(self.system_prompt, query_text, model=self.model) > self.config.context_threshold:
                cleared = scratchpad.clear_oldest_tool_results(self.config.keep_tool_uses)
                if cleared > 0:
                    yield {
                        "type": "context_cleared",
                        "cleared_count": cleared,
                        "kept_count": self.config.keep_tool_uses,
                    }
```

Replace with:

```python
            from app.lib.agent.compaction import should_compact, compact_context
            token_count = scratchpad.estimate_tokens(self.system_prompt, query_text, model=self.model)
            if should_compact(token_count=token_count, threshold=self.config.context_threshold):
                result = compact_context(
                    scratchpad=scratchpad,
                    token_count=token_count,
                    threshold=self.config.context_threshold,
                    keep_tool_uses=self.config.keep_tool_uses,
                )
                if result["cleared"] > 0:
                    yield {
                        "type": "context_cleared",
                        "cleared_count": result["cleared"],
                        "kept_count": self.config.keep_tool_uses,
                        "tier": result["tier"],
                    }
```

**Step 2: Run all harness tests**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/test_harness_litellm.py tests/test_harness_parallel.py tests/test_harness_patch_logging.py tests/test_harness_activity_events.py tests/test_harness_breaker_box.py -v`
Expected: all PASS

**Step 3: Commit**

```bash
git add backend/app/lib/agent/harness.py
git commit -m "feat(agent): wire tiered compaction into harness context management (F-M2)"
```

---

## Task 8: Full Regression Suite + Status Update

**Files:**
- No new files
- Modify: `docs/plans/2026-04-17-agentic-harness-primitive-adoption.md` — update Phase 4 status

**Step 1: Run full test suite**

Run: `/Users/mk/Documents/Work/nirvana/.venv/bin/python -m pytest tests/ -v --tb=short`
Expected: all PASS

Fix any regressions.

**Step 2: Update status table**

In `docs/plans/2026-04-17-agentic-harness-primitive-adoption.md`, update the Phase 4 row:

```
| 4 — Context Scaling | Complete (2026-04-21) | — | — | Layered prompts (system/session/turn); session memory via Haiku; tiered compaction |
```

**Step 3: Commit**

```bash
git add docs/plans/2026-04-17-agentic-harness-primitive-adoption.md
git commit -m "docs: mark Phase 4 complete in adoption plan"
```

If test fixes were needed:
```bash
git add backend/tests/
git commit -m "test: fix assertions for Phase 4 changes"
```

---

## Verification Checklist

After all tasks, confirm these invariants hold:

- [ ] `system_layer()` returns identical output on repeated calls (cache-friendly)
- [ ] `system_layer()` does NOT contain dates, memory facts, or session-specific content
- [ ] `session_layer()` contains the date, memory facts, skills, and session summary
- [ ] `build_system_prompt()` still works (backward compat) and returns system + session layers
- [ ] `Conversation.session_memory` column exists, stores/retrieves JSON
- [ ] `extract_session_summary()` calls Haiku and returns `{"summary": ..., "key_facts": [...]}`
- [ ] Harness calls extraction on "done" when `session_memory_enabled=True` and `conversation_id` set
- [ ] `compact_context()` runs Tier-1 then Tier-2 when needed
- [ ] Harness uses `compact_context()` instead of inline `clear_oldest_tool_results()`
- [ ] All existing tests pass (no regressions from Phases 0-3)
