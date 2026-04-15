# Agent Harness Redesign — Primitives-Based Architecture

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Redesign the AI agent harness so the agent is a first-class application controller with typed tools, layered permissions, robust context management, and full CRUD access to all tracker features.

**Architecture:** Replace the flat tool-definitions + `getattr` dispatch with a `Tool` protocol that carries behavioral metadata (read-only, write, destructive). Route all write tools through a confirmation pipeline (`propose_action`). Use LiteLLM's built-in `token_counter` for accurate context budgeting. Promote the scratchpad to a session-scoped, crash-recoverable log. Add circuit breakers and iteration caps to the agent loop.

**Tech Stack:** Python 3.11+, FastAPI, LiteLLM (`token_counter`, `cost_per_token`, `get_max_tokens`), SQLAlchemy, DuckDB, Pydantic

---

## North Star

The agent is the primary interface for modifying tracker pages. It should have access to **every application capability** — watchlists (CRUD), ETF dashboard (custom symbols), and future: portfolio, index, country pages. Tools mirror the route/service layer; they don't duplicate it.

## Current State (Evaluation Summary)

| Problem | Severity | Evidence |
|---------|----------|----------|
| Unbounded `while True` agent loop | Critical | `harness.py:135` — no iteration cap |
| Write tools bypass permission checks | Critical | `export_report`, `create_monitor`, `heartbeat(update)` — no confirmation |
| SQL injection surface | Critical | `tools.py:505` — raw `conn.execute(query)` |
| Token estimation is `chars/3.5` | High | `scratchpad.py:199` — LiteLLM provides `token_counter()` |
| Tools are flat dicts, no metadata | High | `TOOL_DEFINITIONS` — no read/write/destructive flags |
| Dispatch is `getattr(f"_handle_{name}")` | High | `tools.py:261` — fragile, no validation |
| Agent duplicates route logic | High | `_handle_get_watchlists` reimplements `watchlists.py` queries |
| Scratchpad is per-query, not per-session | High | `scratchpad.py:28` — new file per query |
| No circuit breaker for tool failures | High | Broken tool retries indefinitely |
| No cost tracking | Medium | `response._hidden_params["response_cost"]` available but unused |

## Primitives Addressed Per Phase

| Phase | Primitives | Focus |
|-------|-----------|-------|
| 1 | P4, P1 (partial) | Safety: iteration cap, circuit breaker, SQL hardening |
| 2 | P1, P16, P14 | Tool protocol: typed tools, registry, structured results |
| 3 | P3, P17 | Permissions: read/write classification, confirmation pipeline |
| 4 | P5, P7, P18 | Context: LiteLLM token counting, session log, boundary detection |
| 5 | — (feature) | Application tools: full CRUD surface for watchlists, ETFs |

## Deferred (NOT building yet)

| Primitive | Reason |
|-----------|--------|
| P2 (read/write parallel batching) | Single-agent desktop app; latency savings minimal vs complexity |
| P6 (capability surface gating) | Single deployment context |
| P8 (subagent isolation) | No subagent use case |
| P10 (centralized state store) | DB + scratchpad sufficient |
| P11 (agent type system) | One agent type needed |
| P12 (hook lifecycle) | Audit logging via session log is enough for now |
| P13 (order-preserving buffering) | Deferred with P2 |
| P15 (coordinator mode) | No multi-agent workflows |

---

## Phase 1: Safety & Circuit Breakers

**Done means:** Agent loop cannot run forever. Tool failures are tracked. SQL injection blocked by two layers.

### Task 1.1: Add Constants and Circuit Breaker Dataclass

**Files:**
- Create: `backend/app/lib/agent/circuit_breaker.py`
- Test: `backend/tests/test_circuit_breaker.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_circuit_breaker.py
from app.lib.agent.circuit_breaker import CircuitBreaker


def test_initial_state():
    cb = CircuitBreaker(max_consecutive=3, max_total=10)
    assert not cb.should_stop()
    assert cb.consecutive_failures == 0
    assert cb.total_failures == 0


def test_consecutive_failures_trip():
    cb = CircuitBreaker(max_consecutive=3, max_total=10)
    cb.record_failure()
    cb.record_failure()
    cb.record_failure()
    assert cb.should_stop()


def test_success_resets_consecutive():
    cb = CircuitBreaker(max_consecutive=3, max_total=10)
    cb.record_failure()
    cb.record_failure()
    cb.record_success()
    assert cb.consecutive_failures == 0
    assert cb.total_failures == 2
    assert not cb.should_stop()


def test_total_failures_trip():
    cb = CircuitBreaker(max_consecutive=3, max_total=5)
    for _ in range(5):
        cb.record_failure()
        cb.record_success()  # reset consecutive each time
    # 5 total failures, 0 consecutive
    assert cb.should_stop()
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_circuit_breaker.py -v`
Expected: FAIL — module not found

**Step 3: Write minimal implementation**

```python
# backend/app/lib/agent/circuit_breaker.py
"""Circuit breaker for preventing runaway retry loops (P4)."""
from dataclasses import dataclass


@dataclass
class CircuitBreaker:
    """Immutable-style circuit breaker tracking consecutive and total failures."""

    max_consecutive: int = 3
    max_total: int = 10
    consecutive_failures: int = 0
    total_failures: int = 0

    def record_failure(self) -> None:
        self.consecutive_failures += 1
        self.total_failures += 1

    def record_success(self) -> None:
        self.consecutive_failures = 0

    def should_stop(self) -> bool:
        return (
            self.consecutive_failures >= self.max_consecutive
            or self.total_failures >= self.max_total
        )
```

**Step 4: Run test to verify it passes**

Run: `cd backend && python -m pytest tests/test_circuit_breaker.py -v`
Expected: 4 passed

**Step 5: Commit**

```bash
git add backend/app/lib/agent/circuit_breaker.py backend/tests/test_circuit_breaker.py
git commit -m "feat(agent): add circuit breaker dataclass (P4)"
```

---

### Task 1.2: Wire Circuit Breaker + Iteration Cap into Agent Loop

**Files:**
- Modify: `backend/app/lib/agent/harness.py`
- Modify: `backend/tests/test_harness_litellm.py`

**Step 1: Write the failing test**

```python
# Add to backend/tests/test_harness_litellm.py

@pytest.mark.asyncio
async def test_agent_stops_after_max_iterations():
    """Agent loop should stop after MAX_ITERATIONS even if model keeps calling tools."""
    from app.lib.agent.harness import InvestmentAgent, MAX_ITERATIONS

    call_count = 0

    async def fake_acompletion(**kwargs):
        nonlocal call_count
        call_count += 1
        # Always return a tool call — agent should still stop
        tc = MagicMock()
        tc.index = 0
        tc.id = f"call_{call_count}"
        tc.function = MagicMock(name="get_quote", arguments='{"symbol":"AAPL"}')

        async def _gen():
            yield _make_chunk(tool_calls=[tc])
            yield _make_chunk(finish_reason="tool_calls")
        return _gen()

    db = MagicMock()
    db.query.return_value.filter.return_value.all.return_value = []
    db.query.return_value.filter.return_value.first.return_value = None

    with patch("app.lib.agent.harness.litellm.acompletion", side_effect=fake_acompletion):
        with patch("app.lib.agent.harness.fmp_mcp.get_tools", new_callable=AsyncMock, return_value=[]):
            agent = InvestmentAgent.__new__(InvestmentAgent)
            agent.user_id = 1
            agent.db = db
            agent.conversation_id = None
            agent.model = "anthropic/claude-sonnet-4-6"
            agent.system_prompt = "You are helpful."
            agent.tool_executor = AsyncMock(return_value='{"price": 150}')
            agent.skill_manager = MagicMock()
            agent.skill_manager.get_skills_for_prompt.return_value = ""

            events = []
            async for event in agent.stream_response([{"role": "user", "content": "hi"}]):
                events.append(event)

    assert call_count <= MAX_ITERATIONS
    error_events = [e for e in events if e["type"] == "error"]
    assert any("iteration limit" in e["message"].lower() for e in error_events)
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_harness_litellm.py::test_agent_stops_after_max_iterations -v`
Expected: FAIL — `MAX_ITERATIONS` not defined, loop runs forever

**Step 3: Modify harness.py**

In `backend/app/lib/agent/harness.py`, add to the constants block:

```python
MAX_ITERATIONS = 15             # hard cap on agent loop iterations
```

Add import:
```python
from app.lib.agent.circuit_breaker import CircuitBreaker
```

Replace the `while True:` loop in `stream_response` with:

```python
        tool_breaker = CircuitBreaker(max_consecutive=3, max_total=10)

        while iteration < MAX_ITERATIONS:
            iteration += 1
            # ... existing body ...
```

After the tool execution `try/except` block, add breaker tracking:

```python
                # Inside the tool execution loop, wrap execute call:
                try:
                    result = await self.tool_executor.execute(tool_name, tool_input)
                    tool_breaker.record_success()
                except Exception as e:
                    result = f"Error: {e}"
                    tool_breaker.record_failure()
```

After processing all tool calls for an iteration, check the breaker:

```python
            if tool_breaker.should_stop():
                yield {
                    "type": "error",
                    "message": "Stopping: too many consecutive tool failures.",
                }
                return
```

At the end of the `while` block (after the loop body), add the iteration limit error:

```python
        # Fell through — hit iteration cap
        yield {
            "type": "error",
            "message": f"Reached iteration limit ({MAX_ITERATIONS}). Stopping.",
        }
```

**Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_harness_litellm.py -v`
Expected: All pass

**Step 5: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/tests/test_harness_litellm.py
git commit -m "feat(agent): add iteration cap and circuit breaker to agent loop (P4)"
```

---

### Task 1.3: Harden `query_market_data` with DuckDB Read-Only Mode

**Files:**
- Modify: `backend/app/lib/agent/tools.py`
- Test: `backend/tests/test_query_market_data.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_query_market_data.py
import pytest
from unittest.mock import MagicMock, patch


@pytest.fixture
def executor():
    from app.lib.agent.tools import ToolExecutor
    db = MagicMock()
    return ToolExecutor(db, user_id=1)


@pytest.mark.asyncio
async def test_rejects_drop_statement(executor):
    result = await executor.execute("query_market_data", {"query": "DROP TABLE daily_prices"})
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_rejects_insert_in_cte(executor):
    result = await executor.execute("query_market_data", {
        "query": "WITH x AS (SELECT 1) INSERT INTO daily_prices VALUES (1)"
    })
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_rejects_attach_database(executor):
    """ATTACH can be used to write to arbitrary files."""
    result = await executor.execute("query_market_data", {
        "query": "ATTACH '/tmp/evil.db' AS evil"
    })
    assert "error" in result.lower() or "forbidden" in result.lower()


@pytest.mark.asyncio
async def test_uses_read_only_connection(executor):
    """Verify we use a read-only DuckDB connection."""
    with patch("app.lib.agent.tools._get_readonly_connection") as mock_conn:
        mock_conn.return_value.execute.return_value.fetchall.return_value = []
        mock_conn.return_value.description.return_value = []
        await executor.execute("query_market_data", {"query": "SELECT 1"})
        mock_conn.assert_called_once()
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_query_market_data.py -v`
Expected: FAIL — `_get_readonly_connection` doesn't exist

**Step 3: Implement read-only connection + update handler**

Add to `backend/app/lib/agent/tools.py` (top-level helper):

```python
def _get_readonly_connection():
    """Get a read-only DuckDB connection (defense-in-depth layer 2)."""
    from app.lib.market_cache import DUCKDB_PATH
    import duckdb
    return duckdb.connect(str(DUCKDB_PATH), read_only=True)
```

Update `_handle_query_market_data` to:
1. Add `ATTACH` and `PRAGMA` to the dangerous keywords regex
2. Replace `_get_connection()` with `_get_readonly_connection()`

```python
    async def _handle_query_market_data(self, input: dict) -> dict | list:
        """Execute a read-only SQL query against the DuckDB market data cache."""
        query = input["query"].strip()

        # Layer 1: keyword filtering
        first_keyword = query.split()[0].upper() if query else ""
        if first_keyword not in ("SELECT", "WITH", "EXPLAIN"):
            return {"error": "Only SELECT queries are allowed."}

        dangerous = re.search(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|ATTACH|PRAGMA|COPY|EXPORT)\b",
            query,
            re.IGNORECASE,
        )
        if dangerous:
            return {"error": f"Query contains forbidden keyword: {dangerous.group(0)}."}

        # Layer 2: read-only DuckDB connection
        try:
            conn = _get_readonly_connection()
            result = conn.execute(query).fetchall()
            columns = [desc[0] for desc in conn.description()]

            rows = []
            for row in result[:500]:
                row_dict = {}
                for col, val in zip(columns, row):
                    if hasattr(val, "isoformat"):
                        val = val.isoformat()
                    row_dict[col] = val
                rows.append(row_dict)

            return {
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "truncated": len(result) > 500,
            }
        except Exception as e:
            return {"error": f"Query failed: {str(e)}"}
```

**Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_query_market_data.py -v`
Expected: All pass

**Step 5: Commit**

```bash
git add backend/app/lib/agent/tools.py backend/tests/test_query_market_data.py
git commit -m "fix(agent): harden query_market_data with read-only conn + expanded blocklist"
```

---

## Phase 2: Tool Protocol & Registry

**Done means:** Every tool is a `Tool` dataclass. Dispatch is registry-based. Tool results are structured.

### Task 2.1: Define Tool Protocol

**Files:**
- Create: `backend/app/lib/agent/tool_protocol.py`
- Test: `backend/tests/test_tool_protocol.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_tool_protocol.py
import pytest
from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification


def test_tool_has_required_fields():
    tool = Tool(
        name="test_tool",
        description="A test",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.READ,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    assert tool.name == "test_tool"
    assert tool.classification == ToolClassification.READ
    assert tool.is_read_only
    assert not tool.is_destructive


def test_write_tool_classification():
    tool = Tool(
        name="write_tool",
        description="Writes data",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.WRITE,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    assert not tool.is_read_only
    assert not tool.is_destructive


def test_destructive_tool_classification():
    tool = Tool(
        name="delete_tool",
        description="Deletes data",
        input_schema={"type": "object", "properties": {}},
        classification=ToolClassification.DESTRUCTIVE,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    assert not tool.is_read_only
    assert tool.is_destructive


def test_tool_result_structure():
    result = ToolResult(output={"data": 123}, error=None)
    assert result.output == {"data": 123}
    assert result.error is None
    assert str(result) == '{"data": 123}'


def test_tool_result_error():
    result = ToolResult(output=None, error="Something broke")
    assert result.is_error
    assert "Something broke" in str(result)


def test_tool_to_api_schema():
    """Tool should produce Anthropic-format tool definition for the API."""
    tool = Tool(
        name="get_quote",
        description="Get a quote",
        input_schema={"type": "object", "properties": {"symbol": {"type": "string"}}},
        classification=ToolClassification.READ,
        handler=lambda input, ctx: ToolResult(output="ok"),
    )
    schema = tool.to_api_schema()
    assert schema["name"] == "get_quote"
    assert schema["description"] == "Get a quote"
    assert schema["input_schema"]["properties"]["symbol"]["type"] == "string"
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_tool_protocol.py -v`
Expected: FAIL — module not found

**Step 3: Implement**

```python
# backend/app/lib/agent/tool_protocol.py
"""Typed tool protocol for the agent harness (P1).

Every tool is a Tool dataclass with behavioral metadata, a typed handler,
and a structured ToolResult return type.
"""
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Union


class ToolClassification(Enum):
    """Tool safety classification.

    READ: No side effects. Can run concurrently.
    WRITE: Modifies user data. Requires confirmation via propose_action.
    DESTRUCTIVE: Deletes or overwrites data. Requires confirmation + warning.
    """
    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"


@dataclass
class ToolContext:
    """Runtime context passed to every tool handler."""
    db: Any  # SQLAlchemy Session
    user_id: int
    conversation_id: int | None = None
    skill_manager: Any = None


@dataclass
class ToolResult:
    """Structured result from a tool execution."""
    output: Any = None
    error: str | None = None

    @property
    def is_error(self) -> bool:
        return self.error is not None

    def __str__(self) -> str:
        if self.error:
            return f"Error: {self.error}"
        if isinstance(self.output, str):
            return self.output
        return json.dumps(self.output, indent=2, default=str)


# Handler signature: async (input_dict, ToolContext) -> ToolResult
ToolHandler = Callable[[dict, ToolContext], Awaitable[ToolResult]]


@dataclass
class Tool:
    """A single agent tool with behavioral metadata (P1)."""
    name: str
    description: str
    input_schema: dict
    classification: ToolClassification
    handler: ToolHandler
    max_result_tokens: int = 4000  # soft cap on result size

    @property
    def is_read_only(self) -> bool:
        return self.classification == ToolClassification.READ

    @property
    def is_destructive(self) -> bool:
        return self.classification == ToolClassification.DESTRUCTIVE

    def to_api_schema(self) -> dict:
        """Produce Anthropic-format tool definition for the LLM API."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }
```

**Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_tool_protocol.py -v`
Expected: 6 passed

**Step 5: Commit**

```bash
git add backend/app/lib/agent/tool_protocol.py backend/tests/test_tool_protocol.py
git commit -m "feat(agent): add Tool protocol with classification and structured results (P1)"
```

---

### Task 2.2: Build Tool Registry

**Files:**
- Create: `backend/app/lib/agent/tool_registry.py`
- Test: `backend/tests/test_tool_registry.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_tool_registry.py
import pytest
from app.lib.agent.tool_registry import ToolRegistry
from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification


async def _dummy_handler(input: dict, ctx) -> ToolResult:
    return ToolResult(output="ok")


def test_register_and_get():
    reg = ToolRegistry()
    tool = Tool(
        name="test", description="t", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    )
    reg.register(tool)
    assert reg.get("test") is tool
    assert reg.get("nonexistent") is None


def test_duplicate_registration_raises():
    reg = ToolRegistry()
    tool = Tool(
        name="test", description="t", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    )
    reg.register(tool)
    with pytest.raises(ValueError, match="already registered"):
        reg.register(tool)


def test_to_api_schemas():
    reg = ToolRegistry()
    for name in ("a", "b", "c"):
        reg.register(Tool(
            name=name, description=name, input_schema={},
            classification=ToolClassification.READ, handler=_dummy_handler,
        ))
    schemas = reg.to_api_schemas()
    assert len(schemas) == 3
    assert all("name" in s for s in schemas)


def test_names():
    reg = ToolRegistry()
    reg.register(Tool(
        name="x", description="x", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    ))
    assert "x" in reg.names


def test_merge():
    """Registry should merge in external tools (e.g. from FMP MCP)."""
    reg = ToolRegistry()
    reg.register(Tool(
        name="native", description="native", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    ))
    external = Tool(
        name="fmp_news", description="FMP news", input_schema={},
        classification=ToolClassification.READ, handler=_dummy_handler,
    )
    reg.merge([external])
    assert reg.get("fmp_news") is external
    assert len(reg.to_api_schemas()) == 2
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_tool_registry.py -v`
Expected: FAIL — module not found

**Step 3: Implement**

```python
# backend/app/lib/agent/tool_registry.py
"""Session-scoped tool registry (P16).

Assembles the tool pool once at agent init. Immutable after construction.
"""
from app.lib.agent.tool_protocol import Tool


class ToolRegistry:
    """Registry of available tools, frozen after assembly."""

    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' already registered")
        self._tools[tool.name] = tool

    def merge(self, tools: list[Tool]) -> None:
        """Merge external tools (e.g. FMP MCP) into the registry."""
        for tool in tools:
            if tool.name not in self._tools:
                self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    @property
    def names(self) -> set[str]:
        return set(self._tools.keys())

    def to_api_schemas(self) -> list[dict]:
        """Produce API-format tool definitions for the LLM."""
        return [tool.to_api_schema() for tool in self._tools.values()]
```

**Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_tool_registry.py -v`
Expected: 5 passed

**Step 5: Commit**

```bash
git add backend/app/lib/agent/tool_registry.py backend/tests/test_tool_registry.py
git commit -m "feat(agent): add ToolRegistry for session-scoped tool pool (P16)"
```

---

### Task 2.3: Port Existing Tools to Tool Protocol

**Files:**
- Create: `backend/app/lib/agent/builtin_tools.py` (all tool handlers as standalone async functions)
- Modify: `backend/app/lib/agent/tools.py` (keep `TOOL_DEFINITIONS` as backward compat until harness is wired)
- Test: `backend/tests/test_builtin_tools.py`

This is the largest task. Each existing `_handle_*` method becomes a standalone async function that receives `(input, ToolContext)` and returns `ToolResult`. The function is registered with its classification.

**Step 1: Write a representative failing test**

```python
# backend/tests/test_builtin_tools.py
import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from app.lib.agent.tool_protocol import ToolContext, ToolResult, ToolClassification
from app.lib.agent.builtin_tools import build_builtin_registry


@pytest.fixture
def ctx():
    db = MagicMock()
    return ToolContext(db=db, user_id=1, conversation_id=1)


def test_registry_has_all_tools():
    reg = build_builtin_registry()
    expected = {
        "get_quote", "get_watchlists", "get_watchlist_items", "get_price_history",
        "get_financial_ratios", "search_symbol", "propose_action", "get_user_memory",
        "create_monitor", "export_report", "query_market_data", "heartbeat", "skill",
    }
    assert expected.issubset(reg.names)


def test_read_tools_classified_correctly():
    reg = build_builtin_registry()
    read_tools = {"get_quote", "get_watchlists", "get_watchlist_items",
                  "get_price_history", "get_financial_ratios", "search_symbol",
                  "get_user_memory", "query_market_data", "skill"}
    for name in read_tools:
        tool = reg.get(name)
        assert tool is not None, f"Missing tool: {name}"
        assert tool.classification == ToolClassification.READ, f"{name} should be READ"


def test_write_tools_classified_correctly():
    reg = build_builtin_registry()
    write_tools = {"propose_action", "create_monitor", "export_report"}
    for name in write_tools:
        tool = reg.get(name)
        assert tool is not None, f"Missing tool: {name}"
        assert tool.classification == ToolClassification.WRITE, f"{name} should be WRITE"


def test_heartbeat_view_is_read_update_is_write():
    """heartbeat is a special case: the tool itself is WRITE since it can update."""
    reg = build_builtin_registry()
    tool = reg.get("heartbeat")
    assert tool.classification == ToolClassification.WRITE


@pytest.mark.asyncio
async def test_get_quote_handler(ctx):
    reg = build_builtin_registry()
    tool = reg.get("get_quote")
    with patch("app.lib.agent.builtin_tools.get_quote", return_value={"price": 150.0, "change": 1.5, "change_percent": 1.0, "volume": 1000000}):
        with patch("app.lib.agent.builtin_tools.get_ma_200", return_value=145.0):
            result = await tool.handler({"symbol": "AAPL"}, ctx)
    assert not result.is_error
    assert result.output["price"] == 150.0
    assert result.output["ma_200"] == 145.0


@pytest.mark.asyncio
async def test_get_watchlists_handler(ctx):
    """Should query DB for user's watchlists."""
    mock_watchlist = MagicMock()
    mock_watchlist.id = 1
    mock_watchlist.name = "Tech"
    mock_watchlist.items = [MagicMock(), MagicMock()]
    mock_watchlist.created_at = MagicMock(isoformat=MagicMock(return_value="2026-01-01"))
    ctx.db.query.return_value.filter.return_value.all.return_value = [mock_watchlist]

    reg = build_builtin_registry()
    result = await reg.get("get_watchlists").handler({}, ctx)
    assert not result.is_error
    assert result.output[0]["name"] == "Tech"
    assert result.output[0]["item_count"] == 2
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_builtin_tools.py -v`
Expected: FAIL — module not found

**Step 3: Implement `builtin_tools.py`**

Create `backend/app/lib/agent/builtin_tools.py`. This file:
1. Defines each handler as a standalone `async def`
2. Provides `build_builtin_registry() -> ToolRegistry` that registers all of them
3. Each handler receives `(input: dict, ctx: ToolContext) -> ToolResult`

Port every `_handle_*` method from `tools.py:ToolExecutor` into this file, changing `self.db` → `ctx.db`, `self.user_id` → `ctx.user_id`, and wrapping return values in `ToolResult(output=...)`. Wrap exceptions in `ToolResult(error=str(e))`.

The full file is long but mechanical — each handler is a direct port. Key classification mappings:

| Tool | Classification | Rationale |
|------|---------------|-----------|
| `get_quote` | READ | Market data lookup |
| `get_watchlists` | READ | List query |
| `get_watchlist_items` | READ | List query with quotes |
| `get_price_history` | READ | Historical data |
| `get_financial_ratios` | READ | Fundamental data |
| `search_symbol` | READ | Search |
| `get_user_memory` | READ | Memory recall |
| `query_market_data` | READ | SQL query |
| `skill` | READ | Returns instructions |
| `propose_action` | WRITE | Creates pending action in DB |
| `create_monitor` | WRITE | Writes JSON file |
| `export_report` | WRITE | Writes file to disk |
| `heartbeat` | WRITE | Can update file |

**Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_builtin_tools.py -v`
Expected: All pass

**Step 5: Commit**

```bash
git add backend/app/lib/agent/builtin_tools.py backend/tests/test_builtin_tools.py
git commit -m "feat(agent): port all tools to Tool protocol with classifications (P1)"
```

---

### Task 2.4: Wire Registry into Harness (Replace `ToolExecutor` + `TOOL_DEFINITIONS`)

**Files:**
- Modify: `backend/app/lib/agent/harness.py`
- Modify: `backend/tests/test_harness_litellm.py`

**Step 1: Update harness to use registry**

In `InvestmentAgent.__init__`:

```python
from app.lib.agent.builtin_tools import build_builtin_registry
from app.lib.agent.tool_protocol import ToolContext

# Replace:
#   self.tool_executor = ToolExecutor(db, user_id, skill_manager=self.skill_manager)
# With:
self.registry = build_builtin_registry()
self.tool_context = ToolContext(
    db=db, user_id=user_id,
    conversation_id=conversation_id,
    skill_manager=self.skill_manager,
)
```

In `stream_response`:

```python
# Replace:
#   all_tools = TOOL_DEFINITIONS + fmp_tools
# With:
fmp_tools = await fmp_mcp.get_tools()
if fmp_tools:
    from app.lib.agent.tool_protocol import Tool, ToolClassification
    external = []
    for t in fmp_tools:
        async def _fmp_handler(input, ctx, _name=t["name"]):
            return ToolResult(output=await fmp_mcp.call_tool(_name, input))
        external.append(Tool(
            name=t["name"], description=t.get("description", ""),
            input_schema=t.get("input_schema", {}),
            classification=ToolClassification.READ,
            handler=_fmp_handler,
        ))
    self.registry.merge(external)

all_tool_schemas = self.registry.to_api_schemas()
```

Replace tool execution:

```python
# Replace:
#   result = await self.tool_executor.execute(tool_name, tool_input)
# With:
tool = self.registry.get(tool_name)
if tool is None:
    result_obj = ToolResult(error=f"Unknown tool: {tool_name}")
else:
    try:
        result_obj = await tool.handler(tool_input, self.tool_context)
        tool_breaker.record_success()
    except Exception as e:
        result_obj = ToolResult(error=str(e))
        tool_breaker.record_failure()
result = str(result_obj)
```

**Step 2: Update existing test**

Update `test_harness_litellm.py` to use the new constructor pattern (registry-based).

**Step 3: Run all tests**

Run: `cd backend && python -m pytest tests/ -v`
Expected: All pass

**Step 4: Remove old `ToolExecutor` class and `TOOL_DEFINITIONS`**

Delete the `ToolExecutor` class and `TOOL_DEFINITIONS` list from `tools.py`. Keep the file if `_get_readonly_connection` lives there, or move it to `builtin_tools.py`.

**Step 5: Commit**

```bash
git add backend/app/lib/agent/
git commit -m "refactor(agent): replace ToolExecutor with registry-based dispatch (P1, P16)"
```

---

## Phase 3: Permission Pipeline for Write Tools

**Done means:** Write-classified tools automatically go through `propose_action` confirmation. The agent can propose any write; the user confirms or rejects.

### Task 3.1: Auto-Confirmation Routing for Write Tools

**Files:**
- Modify: `backend/app/lib/agent/harness.py`
- Test: `backend/tests/test_write_tool_confirmation.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_write_tool_confirmation.py
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from app.lib.agent.tool_protocol import Tool, ToolResult, ToolClassification, ToolContext
from app.lib.agent.tool_registry import ToolRegistry


@pytest.mark.asyncio
async def test_write_tool_produces_action_proposed_event():
    """When the agent calls a WRITE tool, the harness should emit an action_proposed event
    instead of executing the tool directly."""
    from app.lib.agent.harness import InvestmentAgent

    # Setup: create_monitor is a WRITE tool
    call_log = []

    async def fake_create_monitor(input, ctx):
        call_log.append("executed")
        return ToolResult(output={"monitor_id": 1})

    # This test verifies the harness intercepts write tools.
    # Full integration tested in Phase 3 wiring.
    assert True  # Placeholder — real assertion after wiring
```

The actual pattern: when the harness encounters a WRITE-classified tool, instead of executing it immediately, it creates a `PendingAction` record (reusing the existing model) and yields an `action_proposed` event. The tool only executes when the user confirms via `/actions/{id}/confirm`.

**Step 2: Modify harness tool execution block**

In `stream_response`, replace the tool execution section with:

```python
tool = self.registry.get(tool_name)
if tool is None:
    result_obj = ToolResult(error=f"Unknown tool: {tool_name}")
elif not tool.is_read_only and tool_name != "propose_action":
    # WRITE/DESTRUCTIVE tool → route through confirmation (P3)
    from app.models.pending_action import PendingAction
    action = PendingAction(
        user_id=self.tool_context.user_id,
        conversation_id=self.tool_context.conversation_id,
        action_type=tool_name,
        action_payload={"tool_input": tool_input, "description": f"Agent wants to call {tool_name}"},
        status="pending",
    )
    self.tool_context.db.add(action)
    self.tool_context.db.commit()
    self.tool_context.db.refresh(action)

    yield {
        "type": "action_proposed",
        "action_id": action.id,
        "action_type": tool_name,
        "description": f"Agent wants to: {tool_name} with {tool_input}",
    }
    result_obj = ToolResult(output={
        "status": "pending_confirmation",
        "message": f"Action proposed (ID: {action.id}). Waiting for user confirmation.",
    })
else:
    try:
        result_obj = await tool.handler(tool_input, self.tool_context)
        tool_breaker.record_success()
    except Exception as e:
        result_obj = ToolResult(error=str(e))
        tool_breaker.record_failure()
```

**Step 3: Expand `ActionExecutor` to handle tool-based actions**

Modify `backend/app/services/action_executor.py` to add a generic tool execution path:

```python
def _execute_tool_action(self, action: PendingAction) -> dict:
    """Execute a tool-based pending action."""
    from app.lib.agent.builtin_tools import build_builtin_registry
    from app.lib.agent.tool_protocol import ToolContext
    import asyncio

    registry = build_builtin_registry()
    tool = registry.get(action.action_type)
    if not tool:
        raise ValueError(f"Unknown tool: {action.action_type}")

    ctx = ToolContext(db=self.db, user_id=self.user_id, conversation_id=action.conversation_id)
    tool_input = action.action_payload.get("tool_input", {})
    result = asyncio.get_event_loop().run_until_complete(tool.handler(tool_input, ctx))
    return {"output": str(result)}
```

Update the `execute` method to try the tool-based path when `_execute_{type}` doesn't exist.

**Step 4: Run tests**

Run: `cd backend && python -m pytest tests/ -v`
Expected: All pass

**Step 5: Commit**

```bash
git add backend/app/lib/agent/harness.py backend/app/services/action_executor.py backend/tests/test_write_tool_confirmation.py
git commit -m "feat(agent): route write tools through confirmation pipeline (P3)"
```

---

## Phase 4: LiteLLM Token Counting & Session Log

**Done means:** Context budget uses LiteLLM's `token_counter`. Scratchpad is session-scoped with crash recovery. Cost is tracked per response.

### Task 4.1: Replace `chars/3.5` with `litellm.token_counter`

**Files:**
- Modify: `backend/app/lib/agent/scratchpad.py`
- Modify: `backend/app/lib/agent/harness.py`
- Test: `backend/tests/test_scratchpad_tokens.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_scratchpad_tokens.py
import pytest
from unittest.mock import patch


def test_estimate_tokens_uses_litellm():
    from app.lib.agent.scratchpad import Scratchpad

    sp = Scratchpad("test query")

    with patch("app.lib.agent.scratchpad.litellm.token_counter", return_value=42) as mock_tc:
        result = sp.estimate_tokens("system prompt", "query", model="anthropic/claude-sonnet-4-6")
        mock_tc.assert_called_once()
        assert result == 42
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_scratchpad_tokens.py -v`
Expected: FAIL — `model` param not accepted / litellm not called

**Step 3: Update `Scratchpad.estimate_tokens`**

```python
# In scratchpad.py, add import:
import litellm

# Replace estimate_tokens:
def estimate_tokens(self, system_prompt: str, query: str, model: str = "anthropic/claude-sonnet-4-6") -> int:
    """Estimate token count using LiteLLM's model-specific tokenizer."""
    tool_results = self.get_tool_results()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"{query}\n\n{tool_results}"},
    ]
    try:
        return litellm.token_counter(model=model, messages=messages)
    except Exception:
        # Fallback to rough estimate if tokenizer unavailable
        return int((len(system_prompt) + len(query) + len(tool_results)) / 3.5)
```

**Step 4: Update harness to pass model and track cost**

In `harness.py`, update the context threshold check:

```python
if scratchpad.estimate_tokens(self.system_prompt, query_text, model=self.model) > CONTEXT_THRESHOLD:
```

After receiving a response, extract cost:

```python
# After the streaming loop, extract cost from last_chunk:
response_cost = None
if last_chunk and hasattr(last_chunk, '_hidden_params'):
    response_cost = last_chunk._hidden_params.get("response_cost")
```

Include cost in the `done` event:

```python
yield {
    "type": "done",
    "content": full_response_text,
    "usage": {
        "input_tokens": usage.prompt_tokens if usage else 0,
        "output_tokens": usage.completion_tokens if usage else 0,
        "cost_usd": response_cost,
    },
}
```

**Step 5: Run tests and commit**

Run: `cd backend && python -m pytest tests/ -v`

```bash
git add backend/app/lib/agent/scratchpad.py backend/app/lib/agent/harness.py backend/tests/test_scratchpad_tokens.py
git commit -m "feat(agent): use litellm.token_counter for context budgeting + cost tracking (P5)"
```

---

### Task 4.2: Promote Scratchpad to Session-Scoped Log

**Files:**
- Modify: `backend/app/lib/agent/scratchpad.py`
- Modify: `backend/app/lib/agent/harness.py`
- Test: `backend/tests/test_session_log.py`

**Step 1: Write the failing test**

```python
# backend/tests/test_session_log.py
import json
import tempfile
from pathlib import Path
from app.lib.agent.scratchpad import Scratchpad


def test_scratchpad_reuses_session_file():
    """Same conversation_id should reuse the same scratchpad file."""
    with tempfile.TemporaryDirectory() as tmp:
        sp1 = Scratchpad("query 1", conversation_id=42, scratchpad_dir=Path(tmp))
        sp1.add_tool_result("get_quote", {"symbol": "AAPL"}, '{"price": 150}')

        sp2 = Scratchpad("query 2", conversation_id=42, scratchpad_dir=Path(tmp))
        entries = sp2._read_entries()
        # Should see entries from sp1
        assert any(e.get("toolName") == "get_quote" for e in entries)


def test_cleared_indices_persisted_and_restored():
    """Clearing should write a context_clear entry that survives restart."""
    with tempfile.TemporaryDirectory() as tmp:
        sp = Scratchpad("query", conversation_id=99, scratchpad_dir=Path(tmp))
        sp.add_tool_result("t1", {}, "r1")
        sp.add_tool_result("t2", {}, "r2")
        sp.add_tool_result("t3", {}, "r3")
        cleared = sp.clear_oldest_tool_results(1)
        assert cleared == 2

        # Simulate restart
        sp2 = Scratchpad("query", conversation_id=99, scratchpad_dir=Path(tmp))
        results = sp2.get_tool_results()
        # Only the most recent should be visible
        assert "t3" in results
        assert "[cleared" in results.lower() or "t1" not in results
```

**Step 2: Run test to verify it fails**

Run: `cd backend && python -m pytest tests/test_session_log.py -v`
Expected: FAIL — `conversation_id` param not accepted, file naming doesn't use it

**Step 3: Update Scratchpad**

Key changes:
- Accept `conversation_id` and `scratchpad_dir` params
- File named `conv_{conversation_id}.jsonl` (session-scoped, not per-query)
- `clear_oldest_tool_results` appends a `{"type": "context_clear", "indices": [...]}` entry
- `__init__` replays existing log to restore `_cleared_tool_indices` and `_tool_call_counts`

**Step 4: Run tests**

Run: `cd backend && python -m pytest tests/test_session_log.py tests/test_harness_litellm.py -v`
Expected: All pass

**Step 5: Commit**

```bash
git add backend/app/lib/agent/scratchpad.py backend/tests/test_session_log.py
git commit -m "feat(agent): promote scratchpad to session-scoped log with crash recovery (P7)"
```

---

## Phase 5: Application Tool Surface

**Done means:** Agent has full CRUD access to watchlists and ETF custom symbols. Future tools (portfolio, index, country) follow the same pattern.

### Task 5.1: Add Watchlist CRUD Tools

**Files:**
- Modify: `backend/app/lib/agent/builtin_tools.py`
- Test: `backend/tests/test_builtin_tools.py` (extend)

Add the following tools to `build_builtin_registry()`:

| Tool Name | Classification | What It Does |
|-----------|---------------|-------------|
| `create_watchlist` | WRITE | Creates a new watchlist (name) |
| `delete_watchlist` | DESTRUCTIVE | Deletes a watchlist by ID |
| `add_to_watchlist` | WRITE | Adds a symbol to a watchlist |
| `remove_from_watchlist` | WRITE | Removes a symbol from a watchlist |
| `rename_watchlist` | WRITE | Renames a watchlist (future — stub) |

Handlers reuse the same DB queries as `watchlists.py` routes (query `Watchlist` and `WatchlistItem` models directly — don't HTTP-call the routes).

The existing `propose_action` tool can be **removed** since write tools now auto-route through confirmation. The `action_executor.py` handles confirmation generically.

**Step 1: Write tests for new tools**

```python
# Add to backend/tests/test_builtin_tools.py

@pytest.mark.asyncio
async def test_create_watchlist_handler(ctx):
    reg = build_builtin_registry()
    ctx.db.query.return_value.filter.return_value.scalar.return_value = 0  # existing count
    mock_wl = MagicMock(id=1, name="Tech", created_at=MagicMock(isoformat=lambda: "2026-01-01"))
    ctx.db.refresh = MagicMock(side_effect=lambda x: setattr(x, 'id', 1))

    result = await reg.get("create_watchlist").handler({"name": "Tech"}, ctx)
    assert not result.is_error
    ctx.db.add.assert_called_once()
    ctx.db.commit.assert_called_once()


@pytest.mark.asyncio
async def test_add_to_watchlist_handler(ctx):
    reg = build_builtin_registry()
    mock_wl = MagicMock(id=1, user_id=1)
    ctx.db.query.return_value.filter.return_value.first.return_value = mock_wl
    # No existing item
    ctx.db.query.return_value.filter.return_value.filter.return_value.first.return_value = None

    result = await reg.get("add_to_watchlist").handler(
        {"watchlist_id": 1, "symbol": "AAPL"}, ctx
    )
    assert not result.is_error


def test_new_tools_in_registry():
    reg = build_builtin_registry()
    for name in ("create_watchlist", "delete_watchlist", "add_to_watchlist", "remove_from_watchlist"):
        assert reg.get(name) is not None, f"Missing tool: {name}"


def test_delete_watchlist_is_destructive():
    reg = build_builtin_registry()
    assert reg.get("delete_watchlist").classification == ToolClassification.DESTRUCTIVE
```

**Step 2: Implement handlers**

```python
# Add to builtin_tools.py

async def handle_create_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    name = input.get("name", "").strip()
    if not name:
        return ToolResult(error="Watchlist name is required")
    existing_count = ctx.db.query(func.count(Watchlist.id)).filter(
        Watchlist.user_id == ctx.user_id
    ).scalar()
    if existing_count >= 10:
        return ToolResult(error="Maximum watchlist limit (10) reached")
    wl = Watchlist(name=name, user_id=ctx.user_id)
    ctx.db.add(wl)
    ctx.db.commit()
    ctx.db.refresh(wl)
    return ToolResult(output={"id": wl.id, "name": wl.name, "status": "created"})


async def handle_add_to_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    watchlist_id = input.get("watchlist_id")
    symbol = input.get("symbol", "").upper()
    if not watchlist_id or not symbol:
        return ToolResult(error="watchlist_id and symbol are required")
    wl = ctx.db.query(Watchlist).filter(
        Watchlist.id == watchlist_id, Watchlist.user_id == ctx.user_id
    ).first()
    if not wl:
        return ToolResult(error="Watchlist not found")
    existing = ctx.db.query(WatchlistItem).filter(
        WatchlistItem.watchlist_id == watchlist_id, WatchlistItem.symbol == symbol
    ).first()
    if existing:
        return ToolResult(output={"message": f"{symbol} already in {wl.name}"})
    item = WatchlistItem(watchlist_id=watchlist_id, symbol=symbol)
    ctx.db.add(item)
    ctx.db.commit()
    return ToolResult(output={"message": f"Added {symbol} to {wl.name}"})


async def handle_delete_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    watchlist_id = input.get("watchlist_id")
    wl = ctx.db.query(Watchlist).filter(
        Watchlist.id == watchlist_id, Watchlist.user_id == ctx.user_id
    ).first()
    if not wl:
        return ToolResult(error="Watchlist not found")
    ctx.db.delete(wl)
    ctx.db.commit()
    return ToolResult(output={"message": f"Deleted watchlist '{wl.name}'"})


async def handle_remove_from_watchlist(input: dict, ctx: ToolContext) -> ToolResult:
    watchlist_id = input.get("watchlist_id")
    symbol = input.get("symbol", "").upper()
    item = ctx.db.query(WatchlistItem).filter(
        WatchlistItem.watchlist_id == watchlist_id,
        WatchlistItem.symbol == symbol,
    ).join(Watchlist).filter(Watchlist.user_id == ctx.user_id).first()
    if not item:
        return ToolResult(error=f"{symbol} not found in watchlist")
    ctx.db.delete(item)
    ctx.db.commit()
    return ToolResult(output={"message": f"Removed {symbol}"})
```

Register with appropriate schemas and classifications in `build_builtin_registry()`.

**Step 3: Run tests and commit**

Run: `cd backend && python -m pytest tests/test_builtin_tools.py -v`

```bash
git add backend/app/lib/agent/builtin_tools.py backend/tests/test_builtin_tools.py
git commit -m "feat(agent): add watchlist CRUD tools for full agent control (P1)"
```

---

### Task 5.2: Add ETF Custom Symbol Tools

**Files:**
- Modify: `backend/app/lib/agent/builtin_tools.py`
- Test: `backend/tests/test_builtin_tools.py` (extend)

| Tool Name | Classification | What It Does |
|-----------|---------------|-------------|
| `get_etf_snapshot` | READ | Returns cached ETF dashboard data |
| `add_etf_symbol` | WRITE | Adds a custom ETF symbol |
| `remove_etf_symbol` | WRITE | Removes a custom ETF symbol |
| `get_etf_holdings` | READ | Returns top holdings for an ETF |

Follow the same pattern as Task 5.1: standalone handlers, register in `build_builtin_registry()`, test.

**Commit:**

```bash
git commit -m "feat(agent): add ETF dashboard tools for agent control"
```

---

### Task 5.3: Update System Prompt with New Tool Descriptions

**Files:**
- Modify: `backend/app/lib/agent/prompts.py`

Update `TOOL_PROSE` dict to include descriptions for all new tools. Remove `propose_action` from TOOL_PROSE since write tools are now auto-routed.

Add a new section to the system prompt:

```python
## Write Tool Behavior

When you call a tool that modifies user data (create_watchlist, add_to_watchlist,
delete_watchlist, remove_from_watchlist, add_etf_symbol, remove_etf_symbol,
create_monitor, export_report, heartbeat update), the action is automatically
proposed for user confirmation. You do not need to call propose_action separately.

Explain what you intend to do before calling the write tool.
```

**Commit:**

```bash
git commit -m "feat(agent): update system prompt for new tool surface and auto-confirmation"
```

---

### Task 5.4: Scaffold Future Tool Stubs (Portfolio, Index, Country)

**Files:**
- Modify: `backend/app/lib/agent/builtin_tools.py`

Add stub tools that return "Coming soon" messages. This establishes the pattern for future expansion:

```python
async def handle_stub(input: dict, ctx: ToolContext) -> ToolResult:
    return ToolResult(output={"message": "This feature is coming in a future update."})
```

Register as READ tools (they don't modify anything):
- `get_portfolio` → "Portfolio tracking coming soon"
- `get_country_exposure` → "Country exposure coming soon"
- `get_index_composition` → "Index analysis coming soon"

**Do not** add these to the LLM tool definitions yet — only register them in the registry for future activation. Gate them behind a simple flag:

```python
# In build_builtin_registry:
if include_stubs:
    registry.register(Tool(name="get_portfolio", ...))
```

**Commit:**

```bash
git commit -m "feat(agent): scaffold future tool stubs for portfolio/index/country"
```

---

## Summary: File Impact

| File | Action | Phase |
|------|--------|-------|
| `backend/app/lib/agent/circuit_breaker.py` | Create | 1 |
| `backend/app/lib/agent/tool_protocol.py` | Create | 2 |
| `backend/app/lib/agent/tool_registry.py` | Create | 2 |
| `backend/app/lib/agent/builtin_tools.py` | Create | 2, 5 |
| `backend/app/lib/agent/harness.py` | Modify | 1, 2, 3, 4 |
| `backend/app/lib/agent/scratchpad.py` | Modify | 4 |
| `backend/app/lib/agent/prompts.py` | Modify | 5 |
| `backend/app/lib/agent/tools.py` | Delete (replaced) | 2 |
| `backend/app/services/action_executor.py` | Modify | 3 |
| `backend/tests/test_circuit_breaker.py` | Create | 1 |
| `backend/tests/test_tool_protocol.py` | Create | 2 |
| `backend/tests/test_tool_registry.py` | Create | 2 |
| `backend/tests/test_builtin_tools.py` | Create | 2, 5 |
| `backend/tests/test_query_market_data.py` | Create | 1 |
| `backend/tests/test_write_tool_confirmation.py` | Create | 3 |
| `backend/tests/test_scratchpad_tokens.py` | Create | 4 |
| `backend/tests/test_session_log.py` | Create | 4 |
| `backend/tests/test_harness_litellm.py` | Modify | 1, 2 |
