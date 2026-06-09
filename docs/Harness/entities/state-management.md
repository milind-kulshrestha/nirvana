# State Management

Last Updated: 2026-04-17

## Overview
State management governs how dashboard surfaces evolve as agents act. The system applies immutable state patches, logs mutations, and ensures that user-visible dashboards remain consistent with tool execution.

## State Surfaces
- **Watchlists**: named collections of tracked instruments.
- **Portfolio**: holdings, allocations, and risk metrics.
- **Markets**: market snapshots, movers, and alerts.
- **Analytics**: scans, backtests, and derived signals.

## Update Model
- Tools return **state patches** describing what changed.
- Patches are applied in order, producing a new immutable state.
- All mutations are appended to the state log for auditability.

## Concurrency and Ordering
- Read tools operate in parallel.
- Write patches are serialized to avoid conflicting updates.
- When conflicts occur, patches are resolved by precedence rules (role priority, timestamp, or explicit user choice).

## Derived State
- Aggregations and metrics are derived from core surfaces.
- Derivations are recomputed after patch application and stored as references.

## Connections
- [Tool System](tool-system.md)
- [Dashboard State System](dashboard-state-system.md)
- [Design Primitives](../concepts/design-primitives.md)
