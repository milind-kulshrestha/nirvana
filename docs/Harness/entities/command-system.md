# Command System

Last Updated: 2026-04-17

## Overview
The command system manages user-initiated actions (e.g., slash commands) that operate alongside tools. Commands provide explicit entry points for workflows like context management, dashboard navigation, analytics triggers, or configuration updates. They are distinct from tools: commands are user-triggered actions that may or may not involve agent inference.

## Architecture
### Command Registry
- Commands are registered in a central registry and loaded at startup.
- Commands can be feature-gated to enable or disable capabilities by environment or policy.
- Each command includes name, description, enablement logic, and a handler.

### Command Interface
Each command provides:
- `name`: the command identifier
- `description`: human-readable help text
- `isEnabled`: gate for availability
- `handler`: the execution function
- `argParser`: optional argument parsing

## Command Categories
Common categories for the investment harness include:
- **Context**: compact, context diagnostics, memory utilities
- **Dashboard**: watchlist/portfolio navigation shortcuts
- **Analytics**: run scans, export reports, backtest history
- **Config**: preferences, data refresh policies, display modes
- **Extensions**: skills, plugins, external connectors

## Key Concepts
- **Commands vs Tools**: commands are user-initiated and may trigger tools, but are not themselves tool calls.
- **Command-as-Skill**: some commands can be exposed as skills so agents can invoke them via the skill system.
- **Feature Gating**: commands can be built-time or runtime gated to align with policy or release tier.

## Connections
- [Tool System](tool-system.md) — commands may invoke tools
- [Skill System](skill-system.md) — some commands double as skills
- [Design Primitives](../concepts/design-primitives.md)
