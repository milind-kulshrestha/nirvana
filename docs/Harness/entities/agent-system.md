# Agent System

Last Updated: 2026-04-17

## Overview
The agent system coordinates specialized roles for investment research, market monitoring, analytics/backtesting, and portfolio workflows. Agents operate with scoped tools, instructions, and memory to ensure reliable decisioning and safe dashboard updates.

## Architecture
### Agent Roles
- **Research Agent**: synthesizes fundamentals, narratives, and qualitative insights.
- **Market Monitor**: tracks price/volume events and freshness windows.
- **Analytics/Backtest Agent**: runs scans and backtests as tasks.
- **Portfolio Agent**: manages positions, rebalancing ideas, and risk controls.

### Sub-Agent Isolation
- Sub-agents receive **scoped tool pools**, **budget limits**, and **instruction layers**.
- Context sharing is deliberate: summaries and artifacts, not raw data dumps.
- State mutations route through pending approval flows.

### Instruction Layers
- **System instructions**: compliance, safety, and governance.
- **Team instructions**: house playbooks and conventions.
- **Session instructions**: user-specific goals and constraints.

## Hooks and Skills
- **Hooks**: pre/post tool events for validation, policy enforcement, and context injection.
- **Skills**: reusable investment playbooks (e.g., thesis building, risk review) invoked by agents.

## Task Coordination
Analytics and backtests are treated as explicit tasks with:
- Inputs and run configuration
- Progress signals (queued, running, completed)
- Output artifacts and reproducible snapshots

## Connections
- [Tool System](tool-system.md)
- [Memory System](memory-system.md)
- [Context Lifecycle](../concepts/context-lifecycle.md)
- [Dashboard State System](dashboard-state-system.md)
