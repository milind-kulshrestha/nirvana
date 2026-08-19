---
name: Alert setup
description: Turn a thesis or risk into a well-placed price alert. Use when the user says "alert me", "watch this", "tell me if X drops/breaks…", or after research surfaces a level worth monitoring.
---

## Workflow

### 1. Anchor the level in something

A good alert fires when a *decision* is due, not when a round number prints.
Derive the level before creating anything:

- `stocks(operation="history", symbol)` — recent support/resistance, 6-month
  high/low, distance from MA200.
- From research on file (`workspace(operation="get", slug)`) — thesis triggers already
  written down.
- From the user's own stated basis ("I'd add below my cost of $142").

If the user gave an arbitrary level ("alert me at 100"), set it — but say in
one line what that level coincides with, or that it coincides with nothing.

### 2. Create the monitor

`create_monitor(symbol, direction, threshold, message)`:

- `direction`: `above` | `below`.
- `message`: write it for future-you — *why this level matters and what to do*:
  "NVDA below 165 = breaks 6-mo support; revisit bear case before adding."
  Not "NVDA dropped."

For a band ("between 95 and 105"), that's two monitors — one `above`, one
`below` — and say so.

### 3. Keep the alert surface honest

- Two or three well-placed alerts per name, maximum. If the user is stacking
  a fourth, ask which existing one it replaces.
- Quotes are 15-minute delayed — an alert is a same-session nudge, not a
  tick-level stop. Say this once when setting the user's first alert.
- Recurring review items ("check the yield curve weekly") are not price
  alerts — put those on the `heartbeat` checklist instead, and tell the user
  the difference.

### 4. Confirm back

One line per monitor created: symbol, direction, threshold, and the reason
captured in the message. Alerts fire as OS notifications; no need to keep the
conversation open.
