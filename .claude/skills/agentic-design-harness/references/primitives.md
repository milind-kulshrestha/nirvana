# Agentic Harness Primitives

18 design primitives for building reliable agent infrastructure.
Derived from production agentic systems. Each primitive describes
a structural pattern — not a library or framework choice.

---

## P1: Tool as a Typed Protocol Object

Define every tool as a single object conforming to a uniform interface.
The interface encodes the full lifecycle: input validation, permission
checking, execution, and result serialization. Include metadata for
display (user-facing name, activity description, summary), security
classification (concurrency safety, read-only, destructive), and
behavioral flags (interrupt behavior, deferred loading). Use a builder
that fills fail-closed defaults: `isConcurrencySafe = false`,
`isReadOnly = false`, `isDestructive = false`. This single protocol
makes tools uniformly composable for permission checking, orchestration,
rendering, and analytics without ad-hoc dispatching.

**Key properties:** name, inputSchema (validated), call, checkPermissions,
isConcurrencySafe, isReadOnly, isDestructive, maxResultSize.

---

## P2: Read/Write Partitioning for Concurrent Execution

Partition tool calls into batches: consecutive read-only (concurrency-safe)
tools run in parallel with bounded concurrency; write tools run serially.
Context modifiers from concurrent tools are queued and applied after the
batch completes — never interleaved during execution. This turns read-only
parallelism into a first-class scheduling primitive rather than relying
on the model to avoid conflicts.

**Key invariant:** No concurrent context mutation. Queue modifiers, apply after batch.

---

## P3: Layered Permission Resolution

Permission decisions flow through a strict pipeline with decreasing
automation: automated hooks -> classifier (speculative, async) ->
rule-based checks (allow/deny/ask from config) -> interactive user prompt.
The critical invariant: hook "allow" does NOT bypass config deny/ask rules.
Config rules always run after hook approval. Each decision is a typed union:
`{ behavior: allow|deny|ask, updatedInput?, decisionReason?, message? }`.
Support distinct approval sources (user, hook, classifier) and rejection
sources (hook, user_abort, user_reject).

**Key invariant:** Config deny rules cannot be bypassed by hooks.

---

## P4: Circuit Breakers for Runaway Loops

Prevent infinite retry loops with independent circuit breakers. Track
consecutive failures and total failures as immutable state objects with
pure update functions. After a threshold (e.g., 3 consecutive failures),
stop retrying for the session. Apply this pattern to any operation that
can fail repeatedly: context compaction, permission classification,
API retries, tool execution.

**Pattern:** `{ consecutiveFailures, totalFailures }` -> `recordFailure()` / `recordSuccess()` -> `shouldStop()`.

---

## P5: Multi-Tier Context Compaction

Manage context with tiers of increasing cost:

1. **Micro-compact** (zero cost): clear old tool results before each API
   call, keeping only the N most recent. Strategies: time-based (mutate
   after cache expiry), server-side (cache edits that preserve prompt
   cache), API-managed.
2. **Memory-based compact** (zero cost): replace conversation with
   pre-extracted session memory.
3. **LLM compaction** (1 LLM call): fork a summarizer that produces
   condensed history.

Token budgeting drives tier selection: `effectiveContextWindow - bufferTokens`
sets the trigger threshold.

**Key invariant:** Always have a zero-cost tier that runs before every API call.

---

## P6: Capability Surface Gating

Control which code paths, tools, and features exist per deployment context.
Different builds, environments, or tenants expose different capability
surfaces from the same codebase. Gate features at build time (dead code
elimination), at startup (environment variables, config), or at runtime
(feature flags). Lazy-load gated code to break circular dependencies.
The principle: a single codebase produces multiple capability surfaces
without runtime branching in hot paths.

**Key question:** Can you ship the same binary/bundle to all contexts and
gate capabilities without performance cost?

---

## P7: Append-Only Session Log with Typed Entry Union

Persist session state as an append-only log (e.g., JSONL) where each
entry is a discriminated union of typed entries: transcript messages,
summary messages, file history snapshots, attribution snapshots, mode
changes, content replacement records, etc. Crash recovery replays the
log to reconstruct state. The log is the source of truth — in-memory
state is derived, never authoritative.

**Key invariant:** Any crash at any point produces a replayable log.
Never mutate past entries; append corrections.

---

## P8: Subagent Context Isolation via Environment Forking

When spawning subagents, fork the execution environment with isolated
abort controllers, no-op parent state mutation (async agents can't change
parent UI), cloned content state, and separate denial tracking. But
provide a shared back-channel to the root store for infrastructure
registration (background tasks, session hooks) that must outlive any
single agent. Share the parent's rendered system prompt to preserve
cache across forks.

**Key invariant:** Subagent crash/abort never corrupts parent state.
Subagent can register infrastructure but cannot mutate parent conversation.

---

## P9: Shell Security as Defense-in-Depth Layers

Protect shell execution with multiple independent layers, each sufficient
to block a class of attack even if other layers fail:

- **Syntax analysis**: block command substitution, process substitution,
  dangerous parameter expansion
- **Command blocklist**: block known-dangerous builtins and utilities
- **Permission rule matching**: shell-specific pattern matching with
  wildcards (e.g., `Bash(git *)`)
- **Classifier**: async speculative classification, races user prompt
- **Sandbox**: optional isolated execution environment
- **Semantic exit codes**: command-aware interpretation (grep 1 = no
  matches, not error)

**Key invariant:** No single layer is trusted alone. Each layer blocks
independently.

---

## P10: Centralized Immutable State with Change Notification

Use a minimal store: `createStore(initialState)` returns
`{ getState, setState, subscribe }`. `setState` takes an updater function
`(prev) => next`, uses identity comparison to skip no-ops, then notifies
subscribers. Wrap state in a deep-immutable type to prevent mutation.
The store is the single source of truth for all UI and agent state:
settings, permissions, model config, plugin state, tasks, agent registry,
notifications.

**Key invariant:** State is never mutated in place. All updates go through
the store's updater. Identity comparison gates notification.

---

## P11: Agent Type System with Capability Constraints

Define agent types as typed definitions with explicit capability boundaries.
Each type specifies: allowed/disallowed tools, model selection (can inherit
parent or use a specific model), whether to include project context files,
and a system prompt factory. Examples:

- **Explore**: read-only, fast model, no project context, search-optimized
- **Plan**: read-only, architecture focus, full context
- **General Purpose**: full tool access
- **Verification**: proves code works, independent from implementation agent

Different operational modes (e.g., coordinator) replace the entire agent
type set.

**Key invariant:** Agent types are capability constraints, not suggestions.
Disallowed tools are enforced, not advisory.

---

## P12: Hook Lifecycle as Typed Event Pipeline

Bracket tool execution with hook events: PreToolUse -> execute ->
PostToolUse | PostToolUseFailure. Each stage is an async generator
yielding typed results. Hooks can:

- Modify input (pass-through without permission override)
- Override permissions (allow/deny/ask)
- Block continuation (with stop reason)
- Inject context (additional messages into transcript)
- Modify output (for extensible tool protocols like MCP)
- Cancel (on abort signal)

Each hook result becomes a typed message in the transcript for
auditability.

**Key invariant:** Hook results are visible in the transcript. No silent
permission overrides.

---

## P13: Streaming Execution with Order-Preserving Buffering

Execute tools as they stream in from API responses. Track each tool's
lifecycle: queued -> executing -> completed -> yielded. Run
concurrency-safe tools in parallel; give non-concurrent tools exclusive
access. Buffer results per-tool and emit in arrival order (not completion
order) to preserve conversation coherence. Use a child abort controller
that fires on tool errors to kill sibling processes without aborting the
parent query.

**Key invariant:** Results emit in tool arrival order regardless of
completion order. Sibling abort does not propagate to parent.

---

## P14: Context Modifiers as First-Class Return Values

Tools return `contextModifier: (context) => context` as part of their
result. For serial tools, apply immediately. For concurrent tools, queue
modifiers by tool ID and apply after the entire batch completes. This
lets tools evolve the execution environment (change working directory,
update file state, modify permissions) without global mutable state.

**Key invariant:** Concurrent context modifiers never interleave. Queued,
then applied atomically after batch.

---

## P15: Coordinator as a Distinct Operational Mode

The coordinator/worker architecture is a runtime mode toggle, not a
separate binary. When enabled: the system prompt changes entirely, agent
types are replaced with worker agents, tool pools shrink to coordination
tools (spawn, message, stop), and the coordinator synthesizes findings
and directs workers rather than doing work directly. Session resume
auto-detects mode mismatch and corrects. The coordinator prompt encodes
workflow phases (research -> synthesis -> implementation -> verification),
concurrency rules, and prompt-writing discipline.

**Key invariant:** Coordinator never does tool work directly. Workers
never see the user conversation. Coordinator always synthesizes before
delegating.

---

## P16: Tool Pool Assembly as Session-Scoped Composition

Assemble the tool set per-session: built-in tools + plugin tools,
filtered by deny rules, deduplicated, with exclusions applied. Different
contexts (interactive REPL, SDK, coordinator worker, read-only agent)
see different tool surfaces from the same codebase. The result is an
immutable snapshot for the session. Tool pool assembly is the enforcement
point for P11 (agent type constraints) and P6 (capability gating).

**Key invariant:** Tool pool is frozen per-session. No tool can appear
mid-session that wasn't in the initial assembly (except dynamic plugin
reload).

---

## P17: Permission Queue as Decoupled UI Bridge

Decouple the permission engine from the UI framework via a queue
interface: `push(item)`, `remove(id)`, `update(id, patch)`. The
permission engine produces decisions; the UI consumes and renders them.
Use an atomic `claim()` primitive to handle races between classifier
auto-approval, hook resolution, and user interaction — ensuring exactly
one resolution per permission request.

**Key invariant:** Exactly one resolution per request. Race between
classifier, hook, and user is resolved atomically.

---

## P18: Safe Boundary Detection for State Operations

Define where it's safe to split, compact, or checkpoint the conversation.
Group messages by API round boundaries (not human turn boundaries) to
support agentic single-prompt sessions where the entire workload is one
human turn but many API rounds. The boundary rule: a new group starts
when a new assistant response begins (different message ID). Malformed
inputs (dangling tool_use after truncation) are repaired at API time,
not at boundary detection time.

**Key invariant:** Boundary detection never produces invalid API payloads.
Repair happens downstream, not in the grouping logic.
