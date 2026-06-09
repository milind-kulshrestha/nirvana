# Compaction System

Last Updated: 2026-04-17

## Overview
The compaction system manages context size so agents can operate within model limits while preserving critical investment intelligence. It uses a tiered strategy that progressively summarizes or trims older context, prioritizing data freshness and reproducibility.

## Architecture
### Tier 1: Microcompact (Zero-Cost)
- Clears or replaces old tool results (market data, chart series) with references.
- Preserves the most recent results and tool/use structure.
- Designed to preserve prompt cache and keep dashboards responsive.

### Tier 2: Session Memory Compact (Zero-Cost)
- Replaces older conversation history with a session memory summary.
- Keeps a recent tail of messages and active dashboard context.
- Useful for long-running research sessions without extra LLM cost.

### Tier 3: Full LLM Compaction
- Uses an LLM to create a structured summary when other tiers are insufficient.
- Produces sections: intent, key insights, files/artifacts, errors, pending tasks.
- Restores critical attachments (skills, tool schemas, key artifacts) after compaction.

## Key Concepts
- **Auto-Compact Threshold**: triggered when context budget drops below a buffer.
- **Tool Result Trimming**: replaces heavy outputs with artifact references.
- **Circuit Breaker**: repeated compaction failures disable auto-compact for the session.

## Dashboard-Aware Compaction
- Market data and charts are retained as artifacts referenced by ID.
- Analytics runs keep snapshot metadata for reproducibility.
- Freshness windows (TTL) are re-evaluated after compaction.

## Connections
- [Context Lifecycle](../concepts/context-lifecycle.md)
- [Memory System](memory-system.md)
- [Design Primitives](../concepts/design-primitives.md)
