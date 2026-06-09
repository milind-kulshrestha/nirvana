# Memory System

Last Updated: 2026-04-17

## Overview
The memory system stores durable knowledge for investment workflows without polluting the active context. It separates transient session data from long-term preferences, ensuring agents stay aligned with user goals and research history.

## Memory Tiers
1. **Session Scratchpad**: short-term reasoning, tool outputs, and working notes.
2. **Session Memory**: summaries of recent analysis runs and decisions.
3. **Persistent Memory**: user preferences, risk profile, recurring research rules.
4. **Research Notes**: analyst-quality notes tied to securities or themes.

## Lifecycle
- **Extraction**: agents distill key insights after task completion.
- **Validation**: memory promotion happens only when insights are stable.
- **Retention**: each tier has its own TTL and staleness checks.
- **Usage**: memory is injected as concise summaries to avoid prompt bloat.

## Governance
- Sensitive information requires explicit user approval before persistence.
- Stale or contradictory memories are flagged for review.
- Memory entries are auditable and linked to their source run.

## Connections
- [Context Lifecycle](../concepts/context-lifecycle.md)
- [State Management](state-management.md)
- [Agent System](agent-system.md)
