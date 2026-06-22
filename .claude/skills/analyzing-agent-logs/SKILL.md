---
name: analyzing-agent-logs
description: >
  Analyze nirvana's agent turn logs to surface insights on LLM calls, tool
  usage, tool-design quality, and harness shortcomings, then turn the findings
  into GitHub issues. Use when asked to "analyze agent logs", produce an "agent
  health report", find "which tools error / are unused / are slow", investigate
  agent cost or token usage, audit tool design from real usage, investigate a
  single conversation, debug a specific pain point in one conversation, or "file
  issues from the logs". Nirvana-specific: reads ~/.nirvana/logs/*.jsonl.
---

# Analyzing agent logs

Nirvana writes structured per-turn JSONL to `~/.nirvana/logs/{conversation_id}.jsonl`
(`backend/app/lib/agent/turn_logger.py`): `turn_start`, `llm_call`, `tool_call`,
`context_event`, `turn_end`. This skill turns that telemetry into a findings
report and a confirmed batch of improvement issues.

**Core rule: numbers come from the script, never from your own reading of the
logs.** Hand-counted metrics are how you hallucinate. Run the analyzer and quote
only what it prints. This holds even in focused mode — read perm decisions, tool
order, and errors from `--timeline`, not from eyeballing the JSONL.

## Two modes

This skill runs in one of two modes, decided by the argument:

- **Survey mode** (no argument, or only a date) — analyze *all* conversations,
  surface cross-cutting findings, and propose a consolidated batch of issues.
  Run the full workflow below (steps 1–5).
- **Focused mode** (`/analyzing-agent-logs C25 <pain point>`) — analyze *one*
  conversation and investigate *one* named pain point. Use the focused workflow.

### Parsing the argument

The argument is `[<conversation-ref>] [<pain-point description>]`:
- The conversation ref is the first token if it looks like an id: `C25`, `c25`,
  `25`, or `25.jsonl` → all map to `~/.nirvana/logs/25.jsonl`. Pass it to the
  script verbatim via `--cid` (the script normalizes it).
- Everything after it is a free-text pain point to investigate
  (e.g. "User Permission Window doesn't pop up"). It scopes what you look for —
  it is not something the script understands; *you* interpret the timeline
  against it.
- If no conversation ref is given → survey mode.
- If a pain point is given but no ref → ask which conversation, or run survey
  mode and tell the user a ref narrows it down.

### Confirm scope before any heavy run (mandatory)

Survey mode reads *every* conversation; focused mode reads one. Picking the
wrong mode or the wrong conversation id wastes a long run and sends you down the
wrong investigation. So before running the analyzer, **echo the resolved scope
back in one line and get a yes** when there is any ambiguity:

```
Scope: FOCUSED · conversation C31 · pain point "permission window doesn't pop up". Run?
Scope: SURVEY · all conversations since 2026-06-01. Run?
```

Confirm whenever any of these hold (otherwise just state the scope and proceed):
- the argument has a pain point but the conversation ref is missing or guessed;
- the id is plausibly a typo for a nearby one (you said C27 — did you mean C31?);
- you're about to default to SURVEY because no ref was given, but the user's
  phrasing sounds like they have one conversation in mind ("why did *that* run…").

Never silently fall back from focused to survey. State the mode you're running.

## Focused workflow (single conversation + pain point)

### F1. Run the analyzer scoped to that conversation, with the timeline

```bash
./.venv/bin/python scripts/analyze_agent_logs.py --cid C25 --timeline
```

`--timeline` prints an ordered trace: every `turn_start`/`turn_end`, `llm_call`
(iter, tokens, finish, latency), and `tool_call` with its **`perm`** decision,
**`perm_source`**, `ok` flag, input, and error. This is the script-of-record for
the investigation. If the script errors with "no conversation '…'", it lists the
available cids — re-run with a valid one.

### F2. Trace the pain point through the timeline

Read the timeline against the user's described symptom and form a root-cause
hypothesis. Map common pain points to what to look for:

| Pain point | What to look for in the timeline |
|---|---|
| "permission window doesn't pop up" | `tool_call` rows where `perm=ask` but the action still ran — or `perm=allow`/`perm_source=classification` on a tool the user expected to gate. The `perm_source` tells you whether the decision came from `classification`, a user override, or a default. |
| "agent did X without asking" | a mutating tool (`create_watchlist`, `add_to_watchlist`, …) with `perm` other than `ask`. |
| "tool kept failing / looped" | repeated `tool_call` with `ok=False` + same error; duplicate inputs across iters. |
| "slow / expensive turn" | `llm_call` `dur_ms` and per-turn `cost` in `turn_end`. |
| "agent lost context / forgot" | `context_event` rows (compaction), large `in_tok` growth across iters. |

### F3. Confirm the root cause in source, then report

Cross-reference the relevant code before asserting a cause — cite `path:line`.
For permission questions, read `app/lib/agent/permissions.py` (and how
`perm_source=classification` is decided) and the tool's classification, rather
than guessing from the log alone.

Then write up: **symptom → timeline evidence (quote the script's rows + cids) →
root cause (`path:line`) → fix suggestion.** Offer to file it as an issue, then
follow steps 4–5 (check existing issues, propose, STOP for confirmation, file
only what's approved). Do not file a focused-mode issue without the same
confirmation gate.

## Survey workflow (all conversations)

### 1. Run the analyzer (mandatory first step)

```bash
./.venv/bin/python scripts/analyze_agent_logs.py            # markdown report
./.venv/bin/python scripts/analyze_agent_logs.py --format json   # for filtering
./.venv/bin/python scripts/analyze_agent_logs.py --since 2026-06-01
```

It is read-only — no network, no DB, no file writes. If it reports 0
conversations, stop and check the logs dir / whether the agent has run. Do not
substitute manual JSONL reading for the script.

### 2. Interpret signals (this is your job, not the script's)

The script flags; you decide what it *means* and whether it's worth an issue:

| Signal in report | Likely meaning | Not an issue when… |
|---|---|---|
| Tool `high_error_rate` + same error string | Tool/config bug (e.g. `web_search` → `EXA_API_KEY not configured`: tool offered without a key) | The error is a transient upstream/network blip |
| `used but NOT in builtin registry` | Custom-agent/MCP tools — or a tool name the registry renamed (drift between `tools.py` and the live agent) | Expected: a custom agent legitimately defines its own tools |
| `builtin tools never observed` | Possibly dead/undiscoverable | Small sample — weak evidence; confirm against more logs before filing |
| Duplicate calls (same tool+input) | Missing idempotency/dedup guard, or a prompt that re-issues work | One-off retry after a real failure |
| `batch_averaged_durations` | `harness.py:597` logs `batch_elapsed_ms // n` per tool — real per-tool latency is lost | — (always a real observability gap) |
| `usage_missing` calls / `truncated_responses` | Cost under-counting; output cut at token cap | — |
| No `context_event` ever, despite large turns | Compaction/overflow/breaker paths uninstrumented | Turns never actually overflowed |

Cross-reference the named source files before asserting a root cause (e.g. open
`builtin_tools.py` to confirm a key is checked inside the handler vs. at
registration). Cite `path:line` in findings.

### 3. Group into a small set of high-signal issues

Consolidate — do **not** file one issue per metric. Merge related observability
gaps (batch durations + usage-missing + uncaptured context events) into one
"agent telemetry gaps" issue rather than three. Aim for the few findings that
would actually change the product.

### 4. Check existing issues, then propose — and STOP for confirmation

Before drafting, list current issues to avoid duplicates:

```bash
gh issue list --repo milind-kulshrestha/nirvana --state open --limit 100
```

Present the proposed issues to the user as a batch — each with title, body
(evidence: the script's numbers + sample `cid`s + `path:line` refs), and a
suggested label. **Then stop and wait for explicit approval.** Filing GitHub
issues is outward-facing and irreversible-ish; you create them only after the
user says go.

### 5. File only what was approved

```bash
gh issue create --repo milind-kulshrestha/nirvana \
  --title "…" --body "…" --label "agent"
```

File exactly the approved set — no extras, no "while I'm here" additions.

## Red flags — STOP

- About to state a metric you computed by reading JSONL yourself → run the
  script and quote its output instead. In focused mode, read perm/tool/error
  facts from `--timeline`, not from raw JSONL.
- Given a pain point but skipped `--cid`/`--timeline` and analyzed all convos →
  you ignored the user's focus; re-run scoped to the named conversation.
- About to run `gh issue create` before showing the batch and getting a yes →
  stop; propose-then-confirm.
- About to file one issue per finding → consolidate first.
- Skipping `gh issue list` → you'll create duplicates.
- "The findings are obvious, I'll just file them" → still confirm. Outward-facing
  actions always get a confirmation gate.

## What the script does not do

It only reports. It never creates issues, writes files, hits the network, or
touches the DB. All judgment, grouping, dedup-checking, confirmation, and filing
are this skill's responsibility. Keep the script's schema in lockstep with
`turn_logger.py` if the log format changes.
