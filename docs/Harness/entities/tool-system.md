# Tool System

Last Updated: 2026-04-17

## Overview
The tool system is the universal interface through which agents act on market data, analytics, and dashboard state. Every capability is expressed as a typed tool call with explicit inputs, permissions, and outputs, enabling safe automation and auditable state changes.

## Architecture
### Tool Protocol
- **Typed inputs**: each tool declares an input schema (data, analytics, or dashboard mutation).
- **Classification**: tools are marked as read, write, or destructive to enforce governance.
- **Execution contract**: tools return structured results plus optional state patches (context modifiers).

### Tool Pool Assembly
- Tool pools are **session-scoped**, composed from built-ins plus external connectors.
- Allow/deny rules filter the active pool for compliance or user preferences.
- Sub-agents receive constrained tool pools aligned to their role.

### Tool Results and State Patches
- Read tools return **data payloads** or **artifact references** (e.g., chart snapshots).
- Write tools return **state patches** that update dashboard surfaces (watchlists, portfolio, markets, analytics).
- Heavy outputs are referenced by ID to keep prompts compact.

## Key Concepts
- **ToolUseContext**: execution context with permissions, model settings, and dashboard state accessors.
- **Context Modifiers**: tools return state patches rather than mutating global state directly.
- **Read/Write Partitioning**: read-only tools can run in parallel; write tools run serially.
- **Streaming Execution**: tool results emit in arrival order for live dashboards.
- **Hooked Permissions**: pre/post hooks can augment or block tool calls without bypassing policy.

## Data Flow
1. Agent selects tool(s) based on intent and role.
2. Permissions and hooks evaluate the tool call.
3. Tool executes and returns data + optional state patch.
4. State patch is applied to dashboard surfaces and logged.
5. Results stream back to the agent and UI.

## Configuration
- Concurrency limits for read-only tool batches.
- Approval requirements for write/destructive tools.
- Tool pool allow/deny lists by session, user, or role.

## Connections
- [Design Primitives](../concepts/design-primitives.md)
- [Agent System](agent-system.md)
- [State Management](state-management.md)
- [Dashboard State System](dashboard-state-system.md)
