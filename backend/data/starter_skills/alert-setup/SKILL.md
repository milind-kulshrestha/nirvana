---
name: Alert setup
description: Turn a thesis or risk into a well-placed price or breaking-news alert. Use when the user says "alert me", "watch this", "tell me if X drops/breaks…", or after research surfaces a level worth monitoring.
---

## Workflow

### 1. Anchor the level & check existing alerts

A good alert fires when a *decision* is due, not when a round number prints.
Derive the level and check existing alerts before creating anything:

- `alerts(operation="list", symbol)` — see what is already armed for this ticker.
- `stocks(operation="history", symbol)` — recent support/resistance, 6-month
  high/low, distance from MA200.
- Research on file (`workspace(operation="get", slug)`) — thesis triggers already
  written down.
- The user's own stated basis ("I'd add below my cost of $142").

If the user gave an arbitrary level ("alert me at 100"), set it — but note in
one line what that level coincides with, or that it coincides with nothing.

### 2. Create the alert

Use `alerts(operation="create", ...)` (never legacy `create_monitor` or `propose_action`):

- `symbol`: upper-case ticker (e.g. `NVDA`).
- `condition_type`: `price_above` | `price_below` | `news_breaking`.
- `threshold`: numeric price level (for `price_above` / `price_below`).
- `repeat`: `false` (one-shot, default) or `true` (re-arms after cooldown).
- `on_trigger`: `"notify"` (Companion Inbox, default), `"investigate"` (runs an
  autonomous AI brief on trigger and posts to Inbox), or `"run_workflow"` (refreshes
  `on_trigger_view_slug`). Offer `"investigate"` when the user wants Nirvana to
  explain *why* a level broke.
- `message`: write it for future-you — *why this level matters and what to review*:
  "NVDA below 165 = breaks 6-mo support; revisit bear case before adding."
  Not "NVDA dropped."

For a band ("between 95 and 105"), create two alerts — one `price_above`, one
`price_below` — and say so.

### 3. Keep the alert surface honest

- Two or three well-placed alerts per name, maximum. If the user is stacking
  a fourth, ask which existing one to update (`operation="update"`) or replace.
- Yahoo Finance quotes may be ~15-minute delayed — a price alert is a same-session
  nudge, not a tick-level stop. Say this once when setting the user's first alert.
- Recurring periodic reviews ("check the yield curve weekly") are not price
  alerts — suggest a scheduled dashboard view (`workspace` with `workflow.schedule`,
  using the `view-authoring` skill) instead.

### 4. Confirm back

One line per alert created: symbol, `condition_type`, threshold (or sensitivity),
`on_trigger` mode, and the reason captured in `message`. Triggered alerts persist
in the **Companion Inbox**, surface as a desktop notification (or in-app toast on
web), and run any configured autonomous investigation or workflow; no need to keep
the conversation open.
