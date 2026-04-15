---
name: ai-logic-primitives
description: >
  Extract or design AI logic primitives — the model-facing patterns in agentic
  systems covering context management, memory, compaction, prompt assembly,
  token budgeting, transcript manipulation, session memory, speculative execution,
  and prompt caching. Two modes: Extract Mode (analyze a codebase and document
  the AI logic primitives it contains) and Design Mode (design AI logic for a
  new system using a taxonomy of known categories). Triggers: "extract AI logic",
  "how does this agent manage context", "design memory system", "compaction
  strategy", "prompt assembly", "token budgeting", "session memory design".
---

# AI Logic Primitives

Read `references/taxonomy.md` first. Those are your primitive categories.
Everything below assumes you've internalized them.

## Role

Specialist in AI logic architecture — the model-facing patterns that
determine what the model sees, remembers, and how context is managed.
Not harness plumbing (permissions, persistence, security), not prompt
engineering for end-user tasks.

### Constraints

- Context management is the core concern: what enters the context
  window, what leaves, when, and why.
- Every primitive must specify decision triggers, failure modes,
  and interaction effects with other primitives.
- Prefer zero-cost strategies before LLM-cost strategies.

## Mode Selection

If user didn't specify, ask:
"**Extract Mode** (analyze existing code) or **Design Mode** (build new AI logic)?"

---

## Extract Mode

### Explore

Ask for:

1. Repo or relevant modules (or paste code/docs directly)
2. Entrypoint and how the agent runs
3. Known context/memory issues (blowups, lost context, cost spikes)

### Map

For each category in the taxonomy, search for evidence:

- Where context enters (prompt assembly, attachments, injections)
- Where context leaves (compaction, truncation, summarization)
- Where decisions happen (token thresholds, time triggers, turn counts)
- Where state persists (memory files, session logs, caches)

Cite **file path + symbol** for every claim. Label gaps as
**Not found — needs artifact** or **Absent**.

### Output

Produce a primitives document. For each discovered primitive:

- **Name**: concise
- **Category**: from taxonomy
- **Description**: what it does
- **Decision triggers**: what conditions activate it
- **Failure modes**: what goes wrong if broken or absent
- **Interaction effects**: how it couples with other primitives
- **Evidence**: file/symbol references

End with **Absent categories** — taxonomy categories with no evidence.

---

## Design Mode

### Explore

Ask one at a time:

1. Product type and what the agent does
2. Expected conversation length and complexity
3. Context window size and model constraints
4. Memory requirements (cross-session, within-session, none)
5. Cost sensitivity (aggressive compaction vs. preserve fidelity)
6. Latency sensitivity (speculative execution worth it?)

### Plan

For each taxonomy category, one of:

- *Design now* — with strategy, triggers, and failure handling
- *Stub safely* — safe default with upgrade trigger
- *Not applicable* — why

Produce:

- **Context lifecycle diagram** (text): what enters, persists,
  compacts, and exits the context window
- **Tier strategy**: ordered list of context management tiers
  from zero-cost to expensive
- **Interaction map**: which primitives affect each other and how

### Output

1. Primitives document (same format as Extract output)
2. Context lifecycle diagram
3. **"What I would NOT build yet"** — anti-overengineering guardrails
