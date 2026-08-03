# Harness Parity & the Factory Line — roadmap design

Date: 2026-08-02 · Status: green-lit 2026-08-02 — epics #200–#207, stories #208–#211, bugs #212–#213 filed; /factory built via PR #214

## Goal

Take the open backlog (per `workspace/nirvana-state-of-play.html`) plus a new
harness-parity ambition and turn them into one ordered, factory-drainable
roadmap. Close the gap between the Nirvana agent harness and Claude Code /
opencode, add a neuro-symbolic guardrail + eval layer, wire Devin CLI into the
workflow, and fix documentation drift with a durable sync rule.

## Locked decisions (from the grill, 2026-08-02)

| # | Decision | Choice |
|---|----------|--------|
| G1 | Harness parity bar | All four: subagents + orchestration, hooks + skills, stronger code execution, full MCP client |
| G2 | "Evaluation system" meaning | Both, staged: runtime guardrails first, offline eval suite after |
| G3 | Sequencing vs existing backlog | Harness first — right after tool rationalization; market intelligence (#180) rides on top |
| G4 | Devin CLI role | Review lane + grunt work only; never design-sensitive stories; never merges |
| G5 | /factory decisions D1–D7 | All recommendations accepted (batch test gate, existing child issues, draft PRs, concurrency 3, no dep-DAG in v1, brief in state + optional plan doc, raw JSON manifest) |
| G6 | Report delivery + feedback | ~~Email via `scripts/now_what.py` mailer~~ **GitHub Pages** (revised 2026-08-02: local sendmail has no relay — Postfix down, messages queue into a black hole). Reports publish to the `gh-pages` branch → `https://milind-kulshrestha.github.io/nirvana/`; feedback = plain-language message next session; localStorage widget demoted to offline fallback |
| G7 | Docs sync | Per-PR doc-impact gate + one-time drift-audit epic |
| G8 | Ontology v1 shape | Pydantic at the door + declarative Python rules module before mutations; no graph DB/OWL unless rules outgrow it |
| G9 | Subagents v1 | Generic `delegate_task` engine + three named roles (fact-checker, deep-researcher, coder); highlight→subagent as UI entry |
| G10 | Model routing | Anthropic-only for now; multi-provider stays a LiteLLM config option, not a designed-in feature |
| G11 | Filing gate | Report first; GitHub epics/issues file only after the user's green-light reply |

## The five tracks

### Track 0 — Clear the decks (manual, this week)

- Merge `feat/unified-scheduler-dashboard` (closes the Workflows epic).
- Review/merge the 8 open swarm PRs; run `/loop done` to reconcile.
- File the two safety bugs from the Issue Log: the rogue TSLA/IBM view
  (execution breach — becomes the motivating case for H1) and the silent
  credits-exhausted stop. Link the chat-flicker note to #4.

### Track 1 — Build the factory line (workflow tooling epic)

1. **/factory command** per `workspace/factory-buildout-report.html` with all
   D-decisions locked: `.claude/commands/factory.md`,
   `.claude/hooks/factory_status.py`, settings + gitignore wiring, one
   CLAUDE.md paragraph. Inherits the /loop worktree-isolation fix
   (pre-created worktrees + `cd`, `python -m pytest`) as a hard requirement.
2. **Report pipeline v2.** One template family, three report kinds:
   - *design report* — decisions + recommendations, sent **before** building; the gate.
   - *status report* — mid-drain burndown: PRs open, blocked stories, red tests.
   - *ship report* — what merged, what closed, review cost.
   Delivery: copy the rendered HTML onto the `gh-pages` branch (worktree,
   commit, push) and update its `index.html`; stable URL per report at
   `https://milind-kulshrestha.github.io/nirvana/<report>.html`. (Email via
   `now_what.py send` is dead on this machine — no sendmail relay.) Feedback
   channel = the user's plain-words message next session, treated as the gate
   verdict. Update `docs/templates/factory-report-prompt.md` accordingly.
3. **Devin CLI integration** (two lanes, both bounded):
   - *Review lane:* after the factory opens draft PRs, dispatch
     `devin -- review PR #N against the linked issue's acceptance criteria`
     headlessly; findings land as PR comments.
   - *Grunt lane:* doc-sync sweeps, test backfill, lint/dependency chores.
   - Guardrails: no design-sensitive stories; output is comments/draft PRs
     only; one calibration trial before joining the line.
4. **Docs drift audit + sync gate.** One-time audit: refresh `docs/Harness/`
   (stale since 2026-04-17) against real code, regenerate `.codesight`,
   reconcile CLAUDE.md and skills. Ongoing rule: every factory/flow PR either
   updates affected docs in the same diff or states "no doc impact" in the PR
   body; `/ship` checks the line exists.

### Track 2 — Tool rationalization (dogfood run)

The approved 2026-07-25 plan (37 → ~9 composite tools) becomes the **first
real /factory run** — low-risk epic proves the factory before the harness work
trusts it. The rewritten system prompt ("constitution") follows as its tail
story, per the existing plan.

### Track 3 — Harness parity (six new epics, in order)

Ordering rationale: **safety floor before autonomy ceiling.** Subagents,
hooks, and stronger code execution all expand unattended capability — the
rogue-view class of failure. Guardrails land first.

- **H1 · Guardrails floor (ontology-lite).** Pydantic models for tool params
  *and* results; a declarative rules module evaluated before any mutation
  lands (fail closed → loop back to agent or ask the user). Seed rules:
  every mutation carries a recorded trigger (user turn / workflow run /
  approved schedule); enum-valued fields validated against the domain; no
  side effects until validation passes. Absorbs #132 (undo from state-log
  snapshots). Graph/OWL explicitly deferred.
- **H2 · Subagents & orchestration.** `delegate_task` (#130): isolated
  context, own scratchpad, budget cap, typed result envelope. Named roles:
  fact-checker, deep-researcher, coder. Highlight-on-canvas → subagent as the
  UI entry. Absorbs #131 (agent tools callable from `execute_python`).
- **H3 · Hooks & skills.** Lifecycle hooks (pre/post tool-call,
  session-start, pre-compaction) as user-editable config; markdown skill
  files loaded on demand; agent-authored skills (#129); progressive tool
  disclosure (#133/#134).
- **H4 · Code execution v2.** Persistent kernel sessions, package installs,
  per-conversation file workspace, live coding backend (#108).
- **H5 · Full MCP client.** Multiple servers, stdio + HTTP transports,
  Settings config UI, every MCP tool routed through the existing
  Allow/Ask/Deny permission pipeline.
- **H6 · Offline evals.** Golden recorded tasks (user-blessed conversations)
  replayed after harness changes; scored pass/fail + cost; becomes a factory
  gate for subsequent harness PRs.

**Epic #126 re-parenting map:** #127/#128 (recall, curated memory) slot
between H2 and H3 · #129 → H3 · #130/#131 → H2 · #132 → H1 · #133/#134 → H3.
#126 stays open as the umbrella until its children land in their new homes.

### Track 4 — Market Intelligence (#180)

Unchanged from its 2026-07-20 plan; runs on the finished harness, drained by
the factory.

## Documentation plan

Three audiences, one sync rule:

- **Agent-facing:** CLAUDE.md, `.claude/skills/*`, regenerated `.codesight`.
- **Developer-facing:** `docs/Harness/` (refreshed by the audit),
  `docs/contributing/` (finish #52–#55), `docs/plans/`.
- **End-user:** deferred until there is a second user.

Sync rule: doc impact is part of every PR (update or explicit "no doc
impact"); the drift audit resets the baseline once.

## Non-goals

- Graph DB / RDF / OWL reasoner (revisit only if the rules module outgrows itself).
- Multi-model routing as a product feature (LiteLLM config keeps the door open).
- Concurrent agent *teams* with inter-agent messaging (v2 of H2 at the earliest).
- Dependency DAG in /factory v1 (D5).
- End-user documentation.
- Devin as a swarm build worker.

## What files on green light

Epics: Factory Line (Track 1, 4 stories above) · H1–H6 (Track 3) with
child stories grilled per-epic at each factory phase-1/2 gate · Docs Drift
Audit · plus the two Track-0 safety bugs as plain issues. Tool
rationalization already has its approved plan and needs only its epic + child
issues at drain time.
