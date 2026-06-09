# Skill System

Last Updated: 2026-04-17

## Overview
The skill system provides reusable investment workflows (playbooks) that agents can invoke to structure analysis. Skills are markdown-based, portable, and discoverable at runtime.

## Architecture
### Skill Loading
Skills can be loaded from multiple sources:
- **Bundled skills** (built-in playbooks)
- **User skills** (personalized workflows)
- **Project skills** (workspace-specific)
- **Plugin skills** (extensions)
- **External skills** (from connected tool servers)

### Skill Format
Skills are markdown files with frontmatter metadata:
```yaml
---
name: skill-name
description: What this skill does and when to use it
---
```

### Skill Invocation
- Agents invoke skills via a Skill tool call.
- Skill content is injected into the prompt as context.
- After compaction, invoked skills are re-attached within a token budget.

## Key Concepts
- **Skill Listing**: a compact index of available skills is provided to the model.
- **Argument Substitution**: skill templates can accept parameters passed at invocation.
- **Model Overrides**: skills can request a specific model or effort level.

## Connections
- [Tool System](tool-system.md)
- [Command System](command-system.md)
- [Memory System](memory-system.md)
