# Dashboard State System

Last Updated: 2026-04-17

## Overview
The dashboard state system defines the canonical surfaces that agents can read or mutate: watchlists, portfolio, markets, and analytics. It provides a stable contract for UI updates and agent-driven actions.

## Core Surfaces
- **Watchlists**: lists of tracked symbols, notes, and alert rules.
- **Portfolio**: positions, transactions, allocations, and risk constraints.
- **Markets**: market snapshots, movers, thematic buckets, and alerts.
- **Analytics**: scans, backtests, and chart artifacts.

## State Mutation Flow
1. Agent proposes a dashboard mutation via a write tool.
2. Permission and approval hooks evaluate the request.
3. A pending action is created for user confirmation (when required).
4. Approved actions emit state patches.
5. Patches update the dashboard surfaces and are logged for audit.

## Artifact and Chart Handling
- Chart-heavy outputs are stored as **artifacts** referenced by ID.
- Dashboards render artifacts without embedding full data series in context.
- Analytics outputs keep snapshot metadata for reproducibility.

## Freshness and Validity
- Each surface carries a freshness policy (TTL + refresh rules).
- Agents must confirm data freshness before acting on stale data.
- Staleness warnings are displayed in the UI and surfaced in context.

## Connections
- [Tool System](tool-system.md)
- [State Management](state-management.md)
- [Design Primitives](../concepts/design-primitives.md)
