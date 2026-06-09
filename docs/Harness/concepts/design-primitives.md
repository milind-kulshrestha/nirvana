# Design Primitives (Agentic Investment Harness)

Last Updated: 2026-04-17

This page defines the vendor-agnostic primitives that power an agentic investment research platform for market tracking, analytics/backtesting, and dashboard state updates (watchlists, portfolio, markets, analytics). These are the platform-level "plumbing" patterns that make agent-driven workflows safe, repeatable, and auditable.

## Guiding Goals
- Deterministic state changes: every dashboard mutation is traceable and reviewable.
- Composable tooling: any agent action is expressed as a typed tool call.
- Human-in-the-loop governance: state-changing actions require explicit approval.
- Streaming-first execution: market updates and analytics stream in progressively.
- Context efficiency: large market datasets are summarized or referenced, not dumped.

## Primitive Index

### Tool and Execution Layer
| ID | Name | Key Insight |
| --- | --- | --- |
| IP1 | Tool as Typed Protocol | Every capability (data, analytics, dashboard updates) is a typed tool with explicit schema, permissions, and outputs. |
| IP2 | Read/Write Partitioning | Read-only tools can run in parallel; state-changing tools run serially. |
| IP3 | Streaming Execution | Tools execute as soon as they are requested; results stream in arrival order for live dashboards. |
| IP4 | Context Modifiers as State Patches | Tools return state patches that update dashboard surfaces without direct mutation. |
| IP5 | Tool Pool Assembly | Session-scoped tool pools merge built-ins with external connectors and enforce allow/deny rules. |

### Data and Analytics Layer
| ID | Name | Key Insight |
| --- | --- | --- |
| IP6 | Market Data Contract | Market data is normalized into a canonical contract (symbol, timestamp, source, freshness) before use. |
| IP7 | Analytics Run as Task | Backtests and scans are modeled as explicit tasks with inputs, outputs, and progress states. |
| IP8 | Chart Artifact Pipeline | Heavy chart data is stored as artifacts; dashboards reference artifacts rather than raw series. |
| IP9 | Data Freshness Windows | Every data surface carries a TTL and refresh policy to avoid stale decisions. |

### Governance and Safety Layer
| ID | Name | Key Insight |
| --- | --- | --- |
| IP10 | Hooked Permission Pipeline | Pre/Post hooks can allow, deny, or augment tool calls without bypassing policy. |
| IP11 | Pending Action Approval | Watchlist/portfolio mutations are queued for approval before execution. |
| IP12 | Circuit Breakers | Repeated tool failures or permission denials halt automation and require user input. |

### Context and Memory Layer
| ID | Name | Key Insight |
| --- | --- | --- |
| IP13 | Multi-Tier Memory | User preferences, research notes, and market context are stored in separate tiers with distinct retention. |
| IP14 | Context Budget and Compaction | The system compacts old tool outputs while preserving summaries and active context. |

### State and Persistence Layer
| ID | Name | Key Insight |
| --- | --- | --- |
| IP15 | Append-Only State Log | All dashboard mutations are recorded as events that can be replayed for auditability. |
| IP16 | Reproducible Analysis Snapshots | Analytics runs store their inputs and configuration for repeatability. |

### Agent and Orchestration Layer
| ID | Name | Key Insight |
| --- | --- | --- |
| IP17 | Role-Bound Sub-Agents | Specialized agents have scoped tools, budgets, and responsibilities (research, monitoring, analytics). |
| IP18 | Skill Catalog and Instruction Layers | Skills encode investment playbooks; instructions layer system, team, and session guidance. |

## How the Primitives Compose
1. A user request triggers an agent plan.
2. Agents call typed tools (IP1) using read/write partitioning (IP2) and streaming execution (IP3).
3. Tool results produce state patches (IP4) applied to dashboard surfaces defined in the [Dashboard State System](../entities/dashboard-state-system.md).
4. State changes are logged (IP15) and approved when needed (IP11).
5. Analytics runs and charts are produced as tasks and artifacts (IP7, IP8) with reproducible snapshots (IP16).
6. Memory and compaction keep the context efficient (IP13, IP14).

## Connections
- [Tool System](../entities/tool-system.md)
- [Agent System](../entities/agent-system.md)
- [Memory System](../entities/memory-system.md)
- [State Management](../entities/state-management.md)
- [Context Lifecycle](context-lifecycle.md)
- [Dashboard State System](../entities/dashboard-state-system.md)
