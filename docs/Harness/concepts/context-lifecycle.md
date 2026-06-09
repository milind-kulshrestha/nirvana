# Context Lifecycle

Last Updated: 2026-04-17

This page describes how investment research context enters, persists, and exits the agentic harness. The system is designed to handle large market datasets while keeping dashboards responsive and agent reasoning efficient.

## Definition
The context lifecycle governs the flow of information across the harness: what gets injected into agent prompts, how it is persisted for ongoing workflows, and how it is compacted or archived when it ages out.

## Context Entry
Context enters through four primary channels:
1. **System Guidance**: global instructions, team conventions, compliance constraints, and role definitions.
2. **User Inputs**: direct queries, uploaded documents, or explicit dashboard selections.
3. **Tool Results**: market data, analytics outputs, backtest summaries, and chart artifacts.
4. **Injected Context**: skill content, hook-injected notes, or memory summaries.

## Context Persistence
Information persists based on scope:
- **Immediate Session**: tool results, chart artifacts, and short-term reasoning.
- **Dashboard State**: watchlists, portfolio positions, market snapshots, analytics results (see [Dashboard State System](../entities/dashboard-state-system.md)).
- **Memory Tiers**: user preferences, research notes, and market regimes (see [Memory System](../entities/memory-system.md)).

## Context Exit and Compaction
Context exits the active window via tiered compaction:
- **Tool Result Trimming**: replace heavy outputs with references to stored artifacts.
- **Session Summaries**: summarize older analysis runs and preserve the most recent decisions.
- **Memory Promotion**: persist validated insights (preferences, recurring research rules) into long-term memory.

## Dashboard-Aware Context Rules
- **State surfaces are referenced, not re-hydrated**: agents fetch relevant slices rather than reloading entire dashboards.
- **Analytics are referenced by snapshot IDs**: backtests and scans are pulled on demand to reduce prompt size.
- **Market data freshness is explicit**: each data surface includes a TTL to avoid stale context (see IP9 in [Design Primitives](design-primitives.md)).

## Connections
- [Design Primitives](design-primitives.md)
- [Memory System](../entities/memory-system.md)
- [State Management](../entities/state-management.md)
- [Dashboard State System](../entities/dashboard-state-system.md)
