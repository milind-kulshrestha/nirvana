# AI Logic Primitive Taxonomy

10 categories of model-facing patterns in agentic systems. Each category
is a slot to look for during extraction or fill during design. Categories
are architecture-agnostic — they describe what to solve, not how.

For each discovered or designed primitive, document:
- **Decision triggers**: what conditions activate it
- **Failure modes**: what goes wrong if broken or absent
- **Interaction effects**: how it couples with other primitives

---

## C1: Prompt Assembly

How the system prompt is constructed. Sections, ordering, conditional
inclusion, dynamic injection of context (project files, memory, environment
state). What's static vs. computed per-turn.

- **Look for**: system prompt builders, section registries, template
  rendering, attachment injection, conditional section inclusion
- **Decision triggers**: session start, mode change, tool pool change,
  memory file updates, directory change
- **Failure modes**: prompt bloat (too many sections eat context), stale
  injections (cached context diverges from reality), section ordering
  bugs (critical instructions buried below less important content)
- **Interactions**: C3 (compaction affects what survives in prompt),
  C6 (attachments are a form of prompt assembly), C8 (section ordering
  affects cache hit rates)

---

## C2: Token Budgeting

How the system tracks, estimates, and enforces token usage. Per-turn
projections, hard limits, warning thresholds, blocking thresholds.
Estimation accuracy vs. cost of exact counting.

- **Look for**: token counting/estimation functions, threshold constants,
  warning state calculators, budget enforcement in the query loop,
  per-tool-result size limits
- **Decision triggers**: token count crosses warning/error/blocking
  threshold, after tool results expand context, before each API call
- **Failure modes**: unbounded spend (no hard limit), estimation drift
  (estimate diverges from actual by >10%), over-aggressive limits
  (useful context discarded prematurely), missing per-tool limits
  (one tool result fills entire budget)
- **Interactions**: C3 (triggers compaction tiers), C10 (boundary
  management is the enforcement layer), C6 (injections must be
  budgeted)

---

## C3: Multi-Tier Compaction

How old context is reduced. Zero-cost tiers (clearing tool results,
stub replacement) before expensive tiers (LLM summarization). Tier
selection logic and ordering.

- **Look for**: microcompact, auto-compact, manual compact, compaction
  thresholds, tier priority logic, compactable tool sets, summarizer
  prompts
- **Decision triggers**: token threshold exceeded, time-based cache
  expiry, manual user command, reactive (API rejects prompt-too-long)
- **Failure modes**: compaction loops (compact fires but doesn't free
  enough, retriggers), loss of critical context (instructions compacted
  away), cache invalidation (compaction busts prompt cache), circuit
  breaker absence (infinite retry on irrecoverable state)
- **Interactions**: C2 (token budgeting triggers tiers), C4 (session
  memory provides zero-cost replacement), C9 (boundary detection
  determines safe split points), C8 (compaction is the primary
  cache-breaking event)

---

## C4: Session Memory

How knowledge persists within and across sessions. Extraction (what to
remember), storage (where it lives), injection (how it re-enters
context), and consolidation (how memories merge/prune over time).

- **Look for**: memory extraction prompts, memory file formats, memory
  injection into prompt, auto-dream/consolidation, memory type systems
  (user, project, feedback, reference)
- **Decision triggers**: session end, compaction event, explicit user
  "remember this", periodic consolidation, session resume
- **Failure modes**: memory staleness (remembered facts no longer true),
  memory bloat (too many memories eat context), memory conflicts
  (contradictory memories), missing injection (memories exist but
  never loaded), no verification (memory says X exists but it was
  deleted)
- **Interactions**: C3 (compaction can trigger memory extraction), C1
  (prompt assembly injects memories), C9 (boundaries determine what's
  worth memorizing)

---

## C5: Transcript Manipulation

How the conversation history is transformed before the model sees it.
Message normalization, tool result replacement, content stubbing,
snipping, reordering.

- **Look for**: message normalization functions, tool result size limits,
  content replacement/stubbing, message filtering before API calls,
  tool_use/tool_result pairing enforcement
- **Decision triggers**: per-API-call (normalize before send), tool
  result exceeds size limit, content age threshold, stream fallback
- **Failure modes**: phantom references (model refers to content that
  was stubbed), broken tool_use/tool_result pairing (API rejects
  request), context incoherence (aggressive snipping removes setup
  for later reasoning)
- **Interactions**: C3 (compaction is a form of transcript manipulation),
  C7 (streaming execution order affects transcript shape), C9
  (boundaries must survive manipulation)

---

## C6: Attachment and Context Injection

How dynamic context enters the conversation mid-session. File contents,
hook outputs, plugin resources, nested memory files, skill discovery
results, delta-based updates.

- **Look for**: attachment message types, context injection points in
  the query loop, dedup logic (don't re-inject same content), delta
  attachments (only inject what changed since last injection)
- **Decision triggers**: tool triggers new context (e.g., cd to new
  directory loads new project config), hook injects additional context,
  resource update from external system, memory file change detected
- **Failure modes**: duplicate injection (same file loaded repeatedly),
  context explosion (large attachment blows budget), stale attachments
  (injected content no longer reflects file state), eviction-based
  re-injection (cache evicts entry, causing repeated loads)
- **Interactions**: C1 (prompt assembly includes attachments), C2
  (token budget must account for injections), C5 (transcript
  manipulation may stub old attachments)

---

## C7: Speculative Execution

How the system predicts and pre-computes likely next steps before the
user or model confirms. Speculation on user intent, pipelined API
calls, prompt cache warming.

- **Look for**: speculation state machines (idle/active/accepted/rejected),
  boundary detection for speculation, overlay filesystems for speculative
  writes, speculation accept/reject logic, pipelined suggestions
- **Decision triggers**: assistant turn completes, high-confidence user
  intent prediction, idle time available, previous speculation accepted
- **Failure modes**: wasted compute (speculation rejected), stale
  speculation (user changes direction), state contamination (speculative
  writes leak into real state), cascading speculation (speculating on
  speculated results)
- **Interactions**: C3 (compaction invalidates speculative state), C8
  (speculation can warm prompt cache), C5 (speculated messages must
  be reversible in transcript)

---

## C8: Prompt Cache Optimization

How the system maximizes cache hit rates for the API's prompt caching.
Cache-safe parameter management, break detection, ordering stability,
cache editing mechanisms.

- **Look for**: cache-safe param tracking, prompt cache break detection
  and logging, cache edit mechanisms (server-side deletion without
  local mutation), ordering constraints on prompt sections, cache
  read baseline tracking
- **Decision triggers**: compaction event (resets cache baseline),
  section reordering detected, tool result modification, time-based
  cache expiry (server TTL)
- **Failure modes**: cache thrashing (frequent breaks waste money),
  false positive break detection (flags non-breaks as breaks),
  cache-preserving logic prevents necessary context updates, stale
  cache baseline after recovery
- **Interactions**: C3 (compaction is the primary cache-breaking event),
  C5 (transcript manipulation via cache edits preserves cache), C7
  (speculative execution can warm cache), C1 (prompt section ordering
  determines cache prefix stability)

---

## C9: Model Output Interpretation

How the system parses, validates, and routes model responses. Streaming
chunk assembly, tool_use block extraction, stop reason handling, error
recovery from malformed output.

- **Look for**: streaming response handlers, content block accumulators,
  stop reason dispatchers, fallback/retry logic on malformed responses,
  tool input JSON parsing and validation
- **Decision triggers**: stream chunk arrives, stop_reason received,
  tool_use block completes, max_tokens hit, malformed content detected
- **Failure modes**: partial tool_use (stream cut off mid-block),
  hallucinated tool names (model invokes non-existent tool), malformed
  JSON in tool input, infinite tool loops (model keeps calling same
  tool), unhandled stop reasons
- **Interactions**: C7 (streaming execution consumes parsed output),
  C2 (output token usage feeds budget tracking), C5 (parsed output
  shapes transcript for next turn)

---

## C10: Context Window Boundary Management

How the system detects and responds to approaching or exceeding the
context window. Warning states, blocking limits, reactive recovery
from API rejections. The last line of defense.

- **Look for**: warning/error threshold calculations, blocking limit
  enforcement, reactive compact (triggered by 413/prompt-too-long),
  percent-left calculations, user-facing warning indicators
- **Decision triggers**: token count crosses warning threshold, error
  threshold, blocking limit, API returns prompt-too-long error
- **Failure modes**: silent overflow (no warning before hard failure),
  recovery loop (reactive compact doesn't free enough, retriggers),
  blocking prevents all work (user stuck with no escape), missing
  circuit breaker (infinite reactive compact attempts)
- **Interactions**: C2 (token budgeting feeds thresholds), C3
  (compaction is the recovery mechanism), C9 (boundaries determine
  where to cut when forced)
