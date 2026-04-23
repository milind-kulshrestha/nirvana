# Agentic Harness Primitive Adoption Plan

Last Updated: 2026-04-17
Status: Draft — awaiting review

## Scope

Adopt the 18 investment-specific harness primitives (`IP1`-`IP18`) defined in
[docs/Harness/concepts/design-primitives.md](../Harness/concepts/design-primitives.md)
into the existing agent harness at [backend/app/lib/agent/](../../backend/app/lib/agent/).

This plan is an **evaluation-first** roadmap: score the current state, flag
gaps by severity, then sequence work by value × cost. The project is a
single-user desktop app with a solo maintainer, so the 80/20 bias is
**reliability, audit, and recovery over orchestration and multi-agent**.

---

## 1. Scorecard (IP1-IP18)

Scoring: `0` absent · `1` acknowledged · `2` partial/happy-path · `3` functional
with gaps · `4` solid · `5` exemplary.

### Tool and Execution Layer

| ID | Primitive | Score | Evidence | One-line rationale |
| --- | --- | --- | --- | --- |
| IP1 | Tool as Typed Protocol | 3 | [tool_protocol.py](../../backend/app/lib/agent/tool_protocol.py), `Tool` dataclass | Schema + classification + handler are typed; missing per-tool `checkPermissions`, display/activity metadata, concurrency flag, destructive flag surfaced to UI. |
| IP2 | Read/Write Partitioning | 1 | [harness.py:233](../../backend/app/lib/agent/harness.py:233) `for idx in sorted(pending_tool_calls)` | Classification enum exists but execution is strictly serial; read-only tools don't parallelize. |
| IP3 | Streaming Execution | 2 | [harness.py:171-192](../../backend/app/lib/agent/harness.py:171) | LLM token streaming works; tools execute one-at-a-time after accumulation — no order-preserving concurrent buffer. |
| IP4 | Context Modifiers as State Patches | 0 | `ToolResult(output=..., error=...)` | No `contextModifier` / patch return path. State changes side-effect the DB directly inside tool handlers. |
| IP5 | Tool Pool Assembly | 3 | [tool_registry.py](../../backend/app/lib/agent/tool_registry.py), [harness.py:121-135](../../backend/app/lib/agent/harness.py:121) | Session-scoped, merges built-ins + FMP MCP; no allow/deny filter, no role-scoped subsetting, no immutability enforcement after assembly. |

### Data and Analytics Layer

| ID | Primitive | Score | Evidence | One-line rationale |
| --- | --- | --- | --- | --- |
| IP6 | Market Data Contract | 2 | [openbb.py](../../backend/app/lib/openbb.py), [market_cache.py](../../backend/app/lib/market_cache.py) | Each helper returns its own shape; no canonical `{symbol, timestamp, source, freshness, ttl}` envelope. |
| IP7 | Analytics Run as Task | 0 | N/A | No backtest/scan task model exists yet. |
| IP8 | Chart Artifact Pipeline | 0 | [PriceChart.jsx] renders from live quotes | No artifact store; charts re-fetch series each render. |
| IP9 | Data Freshness Windows | 1 | `_CACHE_TTL_QUOTES = 900` in [market_cache.py](../../backend/app/lib/market_cache.py) | TTLs exist internally but aren't surfaced on tool payloads or in UI. |

### Governance and Safety Layer

| ID | Primitive | Score | Evidence | One-line rationale |
| --- | --- | --- | --- | --- |
| IP10 | Hooked Permission Pipeline | 1 | [harness.py:271-296](../../backend/app/lib/agent/harness.py:271) | One rule only: `is_read_only == False` → `PendingAction`. No pre/post hooks, no classifier, no config allow/deny, no typed decision union. |
| IP11 | Pending Action Approval | 3 | [pending_action.py](../../backend/app/models/pending_action.py), [harness.py:273-296](../../backend/app/lib/agent/harness.py:273) | Works for write tools; lacks action-level audit log beyond the table, timeout/expiry, retry-after-approval continuity. |
| IP12 | Circuit Breakers | 3 | [circuit_breaker.py](../../backend/app/lib/agent/circuit_breaker.py), [harness.py:156,342](../../backend/app/lib/agent/harness.py:156) | Tool-failure breaker only; no breakers for compaction, permission classification, or overflow retries. |

### Context and Memory Layer

| ID | Primitive | Score | Evidence | One-line rationale |
| --- | --- | --- | --- | --- |
| IP13 | Multi-Tier Memory | 2 | [scratchpad.py](../../backend/app/lib/agent/scratchpad.py), [MemoryFact](../../backend/app/models/memory_fact.py) | Tier 1 (scratchpad) + Tier 3 (persistent facts) exist. No Tier 2 session-memory summary, no research-notes tier, no TTLs on facts. |
| IP14 | Context Budget + Compaction | 2 | [harness.py:350-357](../../backend/app/lib/agent/harness.py:350) | Tier-1 micro-compact works; no Tier-2 session-memory compact, no Tier-3 LLM compaction, token budget is a single global constant. |

### State and Persistence Layer

| ID | Primitive | Score | Evidence | One-line rationale |
| --- | --- | --- | --- | --- |
| IP15 | Append-Only State Log | 2 | [scratchpad.py](../../backend/app/lib/agent/scratchpad.py) JSONL | Agent session log is append-only; **dashboard mutations** (watchlist, portfolio) are not logged — they mutate SQL rows directly. |
| IP16 | Reproducible Analysis Snapshots | 0 | N/A | No snapshots. |

### Agent and Orchestration Layer

| ID | Primitive | Score | Evidence | One-line rationale |
| --- | --- | --- | --- | --- |
| IP17 | Role-Bound Sub-Agents | 0 | Single `InvestmentAgent` in [harness.py](../../backend/app/lib/agent/harness.py) | No agent type system, no sub-agent spawn path, no constrained tool pools. |
| IP18 | Skill Catalog + Instruction Layers | 2 | [skills.py](../../backend/app/lib/agent/skills.py), [prompts.py](../../backend/app/lib/agent/prompts.py) | Skill catalog works with system + user skills. Only one instruction layer (system prompt); no team/session layering. |

**Totals:** weighted mean ≈ **1.7/5**. The harness has strong bones (typed tool protocol, session scratchpad, pending-action approval, circuit breaker) but is missing the audit/replay, freshness, and partitioning primitives that make dashboard mutations safe and context management cheap.

---

## 2. Findings by Severity

### Critical

#### F-C1 · No audit trail for dashboard mutations
- **Primitives:** IP4, IP15
- **Evidence:** Write-classed tools create a `PendingAction` row, but once approved, the execution writes directly to SQL (`watchlists`, `watchlist_items`, `portfolio_positions`) with no immutable log of *what changed*, *when*, *why*, or *who approved*. The `PendingAction` row only records the proposal, not the resulting diff.
- **Recommendation:** Introduce an append-only `state_log` (SQLite table or JSONL per-user) that records every accepted patch as `{timestamp, user_id, conversation_id, action_type, before_snapshot, after_snapshot, action_id}`. Tool handlers return a `StatePatch`; the harness applies and logs it atomically.
- **Verification:** Integration test — approve a watchlist-add action; assert a `state_log` entry exists whose `after_snapshot` matches the new DB row. Replay a sequence of patches against a clean DB and assert equivalence.

#### F-C2 · No data-freshness envelope on market tool results
- **Primitives:** IP6, IP9
- **Evidence:** [handle_get_quote](../../backend/app/lib/agent/builtin_tools.py:37) returns the raw provider dict merged with `ma_200`. If the agent reads this on Monday morning with Friday's cached close, nothing signals staleness. `_CACHE_TTL_QUOTES` lives inside [market_cache.py](../../backend/app/lib/market_cache.py) but never reaches the model.
- **Recommendation:** Wrap every market read in a canonical envelope:
  ```python
  { "data": {...}, "meta": {"symbol": "AAPL", "as_of": "2026-04-17T14:30:00Z",
    "source": "fmp", "ttl_seconds": 900, "is_stale": false } }
  ```
  Surface `is_stale` in the system prompt's "when tool reports stale, warn the user before acting" rule.
- **Verification:** Unit test — call `get_quote` with a mocked cache entry aged past TTL; assert `meta.is_stale == True`. Prompt-eval test — with a stale envelope, the agent refuses to place a portfolio mutation without refresh confirmation.

#### F-C3 · Permission pipeline collapses to one binary rule
- **Primitives:** IP10, P3 (no bypass invariant)
- **Evidence:** [harness.py:271](../../backend/app/lib/agent/harness.py:271) — `elif not tool.is_read_only and tool_name != "propose_action":` — is the entire pipeline. There is no way to:
  - Deny an otherwise-allowed read (e.g., block network tool offline).
  - Auto-approve specific safe writes (e.g., creating an empty watchlist).
  - Inject context pre-tool (e.g., "the user already has $X in AAPL").
- **Recommendation:** Introduce a typed permission pipeline:
  ```
  PreToolHook → rule_check(config) → classifier(optional) → user_prompt
  Decision = Allow{source, updated_input?} | Deny{source, message} | Ask
  ```
  Configure rules in `~/.nirvana/config.json` under `permissions: {allow: [...], deny: [...], ask: [...]}`. Hook results become typed transcript messages (P12 invariant: no silent overrides).
- **Verification:** Test table — for each `(tool, classification, config_rule, hook_result)` combo, assert the resolved decision and that it appears in the transcript.

### High

#### F-H1 · No read-only parallelization
- **Primitives:** IP2, IP3
- **Evidence:** [harness.py:233](../../backend/app/lib/agent/harness.py:233) processes `sorted(pending_tool_calls.keys())` sequentially. Ten quote lookups for a watchlist serialize into ~5s instead of running in ~0.5s.
- **Recommendation:** Partition the batch: consecutive `READ` tools run in a bounded `asyncio.gather` (default concurrency=4); `WRITE`/`DESTRUCTIVE` tools serialize. Buffer results per `tool_use_id` and emit events in arrival order.
- **Verification:** Async test — issue a batch of 5 read-only quote calls with injected 200ms delays; assert wall-clock < 600ms and that `tool_result` events arrive in request order.

#### F-H2 · No state patch / context-modifier contract
- **Primitives:** IP4, IP14 (indirect)
- **Evidence:** Tool handlers today either return data or side-effect the DB. Agents can't see what changed, dashboards can't subscribe to agent-driven updates, and compaction can't shrink a result without losing the mutation record.
- **Recommendation:** Extend `ToolResult`:
  ```python
  @dataclass
  class ToolResult:
      output: Any = None
      error: str | None = None
      state_patch: StatePatch | None = None   # NEW
      artifact_ref: str | None = None          # NEW (IP8 hook)
  ```
  Apply patches in the harness (not in handlers) so the apply/log pair is atomic.
- **Verification:** Refactor `handle_add_to_watchlist` to return a patch; assert the DB row and state_log entry are created by the harness, not the handler.

#### F-H3 · Session scratchpad is the ONLY append-only log
- **Primitives:** IP15 (dashboard-level gap)
- **Evidence:** Scratchpad covers tool calls inside a conversation turn. Dashboard surfaces (watchlists, portfolio) have no replayable history — if a SQL write misfires, there's no forensic audit.
- **Recommendation:** Pair with F-C1. The `state_log` is the dashboard-level log; scratchpad stays conversation-scoped. Both are replayable.
- **Verification:** Delete a watchlist row manually, replay state_log, assert reconstructed row matches pre-delete state.

#### F-H4 · Tool pool not immutable after session start
- **Primitives:** IP5, P16 invariant
- **Evidence:** [tool_registry.py:19](../../backend/app/lib/agent/tool_registry.py:19) `merge()` can be called any time. Harness calls it mid-stream on first turn if FMP MCP is available.
- **Recommendation:** Move `merge(fmp_tools)` out of `stream_response` into `__init__`. After init, freeze the registry (raise on mutation). Add an allow/deny filter accepting `~/.nirvana/config.json` patterns.
- **Verification:** Assert `registry.merge(...)` raises after a session marker flag. Assert config deny pattern excludes a matching tool from `to_api_schemas()`.

### Medium

#### F-M1 · Circuit breakers only cover tool failures
- **Primitives:** IP12, P4
- **Evidence:** [harness.py:156](../../backend/app/lib/agent/harness.py:156) tracks tool errors. Context overflow retries use an ad-hoc counter ([harness.py:30](../../backend/app/lib/agent/harness.py:30) `MAX_OVERFLOW_RETRIES`); no breaker on permission-denial loops or future classifier calls.
- **Recommendation:** Extract the `CircuitBreaker` pattern into one shared class and instantiate per loopable operation: `tool_breaker`, `overflow_breaker`, `permission_breaker`, `compaction_breaker`.
- **Verification:** Inject a fake tool that denies 4× in a row; assert the loop exits and the transcript contains a breaker-triggered message.

#### F-M2 · Only Tier-1 compaction exists
- **Primitives:** IP14
- **Evidence:** [harness.py:350-357](../../backend/app/lib/agent/harness.py:350) clears old tool results. There's no summary pass when even that isn't enough.
- **Recommendation:** Add Tier-2 (zero-cost): before a zeroth API call with overflow, replace messages older than N turns with a pre-extracted session-memory stub. Add Tier-3 (LLM): on repeated overflow, fork a cheap summarizer (e.g., `haiku-4-5`) to produce `{intent, key_insights, artifacts, errors, pending}` and swap in.
- **Verification:** Simulate a 20-iteration session; assert Tier-2 fires on iteration ~10 and Tier-3 only when both prior tiers leave budget below buffer.

#### F-M3 · Instruction layers are flat
- **Primitives:** IP18
- **Evidence:** [prompts.py::build_system_prompt](../../backend/app/lib/agent/prompts.py) composes one string.
- **Recommendation:** Split into three concatenated layers: **system** (safety, FMP plan limits, compliance), **session** (user memory facts, open watchlists, portfolio summary), **turn** (skill materialization + query). This makes caching boundaries explicit for the Anthropic prompt cache (5-min TTL).
- **Verification:** Hash each layer separately; assert system hash is stable across turns for prompt-cache hits.

#### F-M4 · No session-memory tier between scratchpad and MemoryFact
- **Primitives:** IP13
- **Evidence:** [MemoryFact](../../backend/app/models/memory_fact.py) is long-term; scratchpad is per-turn. Nothing summarizes *this conversation* for resumption.
- **Recommendation:** Add `session_memory` JSON column on `conversations` table populated by end-of-turn extraction. On resume, inject it as the first user message in the context layer.
- **Verification:** Start a conversation, stop, resume — assert the agent references earlier decisions without replaying the full transcript.

### Low

#### F-L1 · Tool protocol missing display/activity metadata
- **Primitives:** IP1
- **Evidence:** [Tool](../../backend/app/lib/agent/tool_protocol.py) has only `name`, `description`. UI has to guess verbs for streaming status ("Calling get_quote" vs. "Fetching AAPL price").
- **Recommendation:** Add optional `display_name: str` and `activity_template: str` (e.g., `"Fetching quote for {symbol}"`).
- **Verification:** Render a turn in the React UI; assert activity text uses template over raw tool name.

#### F-L2 · No per-tool `checkPermissions`
- **Primitives:** IP1, IP10
- **Evidence:** Permission logic is centralized in harness. Some tools want per-input nuance (e.g., `delete_watchlist` behaves differently on empty vs. non-empty lists).
- **Recommendation:** Add `Tool.check_permissions: Callable[[dict, ToolContext], Decision] | None = None`. Harness defers to it when present, else falls back to classification-based rule.
- **Verification:** Add a `check_permissions` to `delete_watchlist`; assert empty-list deletion auto-approves, non-empty still asks.

### Deferred (`What I would NOT build yet`)

- **IP7 Analytics-run-as-task + IP8 chart artifact pipeline + IP16 reproducible snapshots** — no backtests or scans exist yet. Build these alongside the first analytics feature, not before. A task model without any tasks is pure overhead.
- **IP17 Role-bound sub-agents + coordinator mode (P15)** — single-user app, single agent serving one user at a time. Orchestration is the wrong layer to invest in until a concrete research workflow demands it (e.g., parallel thesis + risk agents). Revisit after F-H1 parallelization; you may find that read-only batching covers 80% of the perceived speed need.
- **Classifier in permission pipeline** — the config allow/deny rules + pending-action queue is the right floor. A learned classifier adds latency, error modes, and training ops without a clear win in a single-user desktop context.
- **Server-side prompt cache edits** — stick to Tier 1-3 compaction. Cache-edit tricks are premature until you have a measurable cache-hit-rate regression.

---

## 3. Phased Adoption Roadmap

Phasing is by **blast radius and dependency**, not alphabetical. Each phase has
a "done means" exit criterion. Phases 1-3 are the 80/20 core; 4-5 are gated
on explicit product pull.

### Phase 0 — Hygiene (0.5 day)

**Goal:** prepare the codebase for the primitive work without behavior change.

1. Extract magic numbers from [harness.py](../../backend/app/lib/agent/harness.py) into a `HarnessConfig` dataclass (`CONTEXT_THRESHOLD`, `KEEP_TOOL_USES`, `MAX_ITERATIONS`, breaker thresholds).
2. Freeze `ToolRegistry` post-init (F-H4 mechanical half): move FMP-MCP `merge()` into `InvestmentAgent.__init__`, add `_frozen` flag.
3. Add a structured `logging` context (`user_id`, `conversation_id`, `iteration`) to every `logger.info/warning` in the harness.

**Done means:** all tests green, no behavior diff, `git grep '100_000\|MAX_ITERATIONS'` returns only the config dataclass.

### Phase 1 — Audit & Safety Floor (3-5 days) · addresses F-C1, F-C3, F-H3

**Goal:** every dashboard mutation is logged, replayable, and went through a typed permission pipeline.

1. **State log** (new table `state_log` + lib `state_log.py`):
   - Fields: `id, user_id, conversation_id, action_type, before_json, after_json, applied_at, pending_action_id, source`.
   - Write path: `apply_patch(db, patch, pending_action_id) -> state_log_row` — single choke point.
2. **Permission pipeline** (new `permissions.py`):
   - Typed `Decision` union (`Allow | Deny | Ask`).
   - Config loader reading `~/.nirvana/config.json → permissions:{allow,deny,ask}` (pattern format: `tool_name:field=value` and `tool_name:*`).
   - Pre/post hooks as an ordered list registered per-harness.
   - Harness calls `permissions.resolve(tool, input, ctx) -> Decision` before executing any tool (read or write).
3. **Transcript visibility:**
   - Emit `{"type": "permission_decision", ...}` event for every Allow/Deny/Ask (P12 no-silent-override invariant).

**Done means:** every write path touches `apply_patch`; replaying `state_log` from a clean DB reproduces the current row set; config-level `deny` blocks a tool even when hook says allow.

### Phase 2 — Data Contract & Freshness (2-3 days) · addresses F-C2

**Goal:** every market-data tool returns the canonical envelope and the agent reasons over freshness.

1. Define `MarketEnvelope` dataclass + `@wraps_market_tool` decorator in [openbb.py](../../backend/app/lib/openbb.py).
2. Refactor `handle_get_quote`, `handle_get_history`, `handle_get_ma_200`, `handle_get_ohlcv`, `handle_get_performance`, `handle_get_estimates`, `handle_get_insider_trading`, `handle_get_fundamentals`, `handle_get_earnings`, `handle_get_analyst_coverage` to return envelopes.
3. Update system prompt ([prompts.py](../../backend/app/lib/agent/prompts.py)) with a "when `meta.is_stale == true`, confirm with user before recommending or mutating" rule.
4. Surface `is_stale` in the React UI `StockRow` via envelope meta.

**Done means:** `grep -n 'return ToolResult(output=' backend/app/lib/agent/builtin_tools.py` shows every market-read wrapped in an envelope; staleness appears in UI; prompt-eval passes the stale-refusal test.

### Phase 3 — Tool Execution Quality (3-5 days) · addresses F-H1, F-H2, F-L1, F-L2, F-M1

**Goal:** read-only tools parallelize, writes return patches, protocol carries UI + permission metadata.

1. **Read/write partitioning (F-H1):** replace sequential `for idx in sorted(pending_tool_calls)` with a batcher that groups consecutive reads, runs them via `asyncio.gather(*, return_exceptions=True)` with concurrency limit 4, and buffers results for in-order emission.
2. **State patch contract (F-H2):** extend `ToolResult` with `state_patch: StatePatch | None`. Migrate write handlers to return patches instead of direct DB writes.
3. **Protocol metadata (F-L1, F-L2):** add `display_name`, `activity_template`, optional `check_permissions` to `Tool`. Wire into the permission pipeline.
4. **Shared breaker (F-M1):** extract one `CircuitBreaker` instance per loopable concern; remove `overflow_retries` local counter.

**Done means:** benchmark — 5 concurrent reads complete in <1.5× single-read latency; all write tools return patches; UI shows activity template strings; one failing classifier (once it exists) won't bring down the tool loop.

### Phase 4 — Context Scaling (2-4 days) · addresses F-M2, F-M3, F-M4

**Goal:** sessions survive long research conversations without context overflow or cache-busting.

1. **Layered prompt (F-M3):** split [build_system_prompt](../../backend/app/lib/agent/prompts.py) into `system_layer()`, `session_layer()`, `turn_layer()`. Concatenate in the harness.
2. **Session memory tier (F-M4):** add `conversations.session_memory` JSON column + end-of-turn extractor using `haiku-4-5`.
3. **Tier-2 and Tier-3 compaction (F-M2):** add `compact_session_memory()` (Tier 2) and `compact_llm_summary()` (Tier 3), driven by the shared token budget.

**Done means:** simulated 30-iteration session stays under budget; prompt-cache hit rate on system layer stays >90% across turns.

### Phase 5 — Analytics & Orchestration (GATED — no work until product pull)

Do not build these speculatively.

- **IP7 Analytics Run as Task** — trigger: first backtest/scan feature lands.
- **IP8 Chart Artifact Pipeline** — trigger: charts exceed ~50KB series and start blowing up prompt size.
- **IP16 Reproducible Analysis Snapshots** — trigger: user asks to "re-run the same analysis from Tuesday".
- **IP17 Role-Bound Sub-Agents** — trigger: a workflow needs two different agent personas in one turn that can't be served by skills.
- **P15 Coordinator Mode** — trigger: F-H1 parallelization proved insufficient for a known workflow.

---

## 4. Verification Strategy

Test categories required for each phase before marking "done":

| Category | Applies to | Example |
| --- | --- | --- |
| **Unit** | every new class (`StatePatch`, `Decision`, `CircuitBreaker`) | `test_decision_typing.py::test_allow_carries_source` |
| **Integration** | every cross-cutting path (tool → permission → patch → log) | `test_watchlist_add_through_harness.py::test_mutation_logged` |
| **Replay** | state_log end-to-end | `test_state_log_replay.py::test_reconstruct_from_clean_db` |
| **Crash-simulation** | scratchpad + state_log | `test_harness_resume.py::test_mid_tool_call_restart` |
| **Benchmark** | parallelization | `test_read_batch_parallelism.py::test_wallclock_under_limit` |
| **Prompt-eval** | freshness, staleness, permission denial | `test_prompt_eval.py::test_stale_data_refusal` |

Harness-level invariants to enforce as assertions (not just tests):

1. **I1:** every row written to a dashboard table has a corresponding `state_log` entry (DB trigger or assertion in `apply_patch`).
2. **I2:** every permission decision is in the transcript.
3. **I3:** `ToolRegistry.merge` after session start raises.
4. **I4:** concurrent tool batches emit results in request-order.
5. **I5:** any crash at any point produces a scratchpad + state_log pair that replays to a valid state.

---

## 5. Anti-Overengineering Guardrails

Pinning these so future me doesn't drift:

- **No coordinator mode** until a concrete workflow needs two personas in one turn.
- **No classifier** — config rules + pending-action is the floor.
- **No multi-agent** (`IP17`) without a real user request that read-only batching can't satisfy.
- **No artifact store** (`IP8`) until chart/series size actually hurts prompt cost.
- **No task model** (`IP7`) without a backtest feature committed.
- **One shared `CircuitBreaker` class** — don't let each concern grow its own retry-tracking variant.
- **State log is append-only.** No edits, no deletes. Corrections go in as new entries with `action_type: "correct"`.

---

## 6. Open Questions for Review

1. Should the `state_log` live in SQLite alongside the OLTP tables, or as per-user JSONL (consistent with scratchpad)? SQLite wins on queryability; JSONL wins on portability and crash-simplicity.
2. Phase 2 envelope adoption: migrate all ten market readers in one PR, or feature-flag per-tool? Recommended: one PR per tool behind a harness-level `WRAP_MARKET_ENVELOPE` flag, flip at the end.
3. Phase 3 parallelism concurrency: 4 feels safe for FMP rate limits. Confirm with FMP plan docs before merging.
4. Phase 4 Tier-3 model: `haiku-4-5` is the obvious default — any reason to pin to a specific version ID?

---

## 7. Status Tracking

| Phase | Status | Owner | Target | Completion criteria |
| --- | --- | --- | --- | --- |
| 0 — Hygiene | Complete (2026-04-18) | — | — | All magic numbers in `HarnessConfig`, registry frozen post-assembly, structured logging wired, 92 tests green |
| 1 — Audit & Safety Floor | Complete (2026-04-18) | — | — | `state_log` replay passes; permission pipeline typed; 35 tests green |
| 2 — Data Contract | Complete (2026-04-18) | — | — | All market tools envelope-wrapped; stale-refusal prompt rule in place; 139 tests green |
| 3 — Execution Quality | Complete (2026-04-21) | — | — | Parallel read executor; state patches logged; activity templates on all tools; BreakerBox per concern; 173 tests green |
| 4 — Context Scaling | Complete (2026-04-22) | — | — | Layered prompts (system/session/turn); session memory via Haiku; tiered compaction; 205 tests green |
| 5 — Analytics & Orchestration | Gated | — | — | Per trigger above |

---

## Connections

- [Design Primitives (IP1-IP18)](../Harness/concepts/design-primitives.md)
- [Context Lifecycle](../Harness/concepts/context-lifecycle.md)
- [Tool System](../Harness/entities/tool-system.md)
- [Agent Harness Redesign Plan (2026-04-05)](2026-04-05-agent-harness-redesign.md)
- Current code: [backend/app/lib/agent/](../../backend/app/lib/agent/)
