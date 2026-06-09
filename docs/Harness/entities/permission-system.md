# Permission System

Last Updated: 2026-04-17

## Overview
The permission system governs every tool invocation and state mutation. It enforces human-in-the-loop approval for write or destructive actions while allowing safe read-only automation.

## Architecture
### Permission Pipeline
1. **Pre-Tool Hooks** — validate input, allow/deny/ask, inject context
2. **Classifier (optional)** — auto-approves safe operations
3. **Rule-Based Checks** — policy allow/deny/ask patterns
4. **Interactive Approval** — user confirmation when needed
5. **Decision** — allow or deny execution

### Approval Sources
- User approval
- Hook-based approval
- Classifier-based auto-approval

### Rejection Sources
- Hook rejection
- User abort or reject

## Key Concepts
- **Permission Modes**: default, auto, read-only, plan/approval-required.
- **Pending Actions**: write operations create queued actions for approval.
- **Circuit Breakers**: repeated denials fall back to prompting instead of auto-deny.
- **Hook Lifecycle**: pre/post hooks can modify input or block continuation.

## Dashboard-Specific Governance
- Watchlist and portfolio mutations always require explicit approval.
- Analytics runs that write outputs to dashboards are treated as write tools.
- Market data reads are parallelized under read-only rules.

## Connections
- [Tool System](tool-system.md)
- [Command System](command-system.md)
- [Design Primitives](../concepts/design-primitives.md)
