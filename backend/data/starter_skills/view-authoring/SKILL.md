---
name: View authoring
description: Authoritative schema for composing saved dashboard views — block kinds, live binding sources, and slug rules. Load before any workspace(operation="save") view call.
---

## View document shape

```json
{
  "schema_version": 1,
  "title": "Semiconductor Margins",
  "description": "NVDA vs AMD margin and valuation watch",
  "subjects": ["NVDA", "AMD"],
  "blocks": []
}
```

- `schema_version` must be `1`. `title` is required. `description` and
  `subjects` (ticker list) are optional but recommended.
- Slug rules: lowercase letters, digits, hyphens; must start with a letter
  (`semi-margins` ✓, `2026-picks` ✗). The view renders at `/views/{slug}`.
- `workspace(operation="save", slug, view)` overwrites the slug —
  `workspace(operation="get", slug)` first when editing.

## Block kinds

Every block needs a `kind`. Data slots take **either** static data **or** a
live `binding` — never both.

### markdown
```json
{"kind": "markdown", "content": "## Why margins matter\n\nFraming prose."}
```

### metric_grid
```json
{
  "kind": "metric_grid",
  "items": [
    {"label": "Gross Margin", "value": "74%", "trend": "up"},
    {"label": "P/E", "binding": {"source": "fundamentals", "symbol": "NVDA", "field": "pe_ratio"}}
  ]
}
```
Each item: `label` (required), then `value` (static) **xor** `binding` (live),
optional `trend`: `up | down | flat` (your assertion — not derived).

### table
Static: `{"kind": "table", "columns": ["symbol", "margin"], "rows": [{"symbol": "NVDA", "margin": "74%"}]}`
Bound: `{"kind": "table", "binding": {"source": "insider_trading", "symbol": "AAPL"}}`

### chart
Bound (preferred): `{"kind": "chart", "binding": {"source": "history", "symbol": "NVDA", "months": 6}}`
Static: `{"kind": "chart", "series": [{"date": "2026-06-01", "close": 120.5}]}`

### quote_card
Always bound: `{"kind": "quote_card", "binding": {"source": "quote", "symbol": "NVDA"}}`

### compute
Script-backed (live): `{"kind": "compute", "script": "momentum-screen", "params": {"top_n": 10}, "label": "Momentum screen"}`
Runs a saved Tier-A Python script (from `save_script`) on load/refresh via `POST /api/bindings/compute` and renders its output/artifacts. A `compute` block without `script` renders an inert placeholder — only omit `script` when explicitly stubbing future computation.

## Binding sources

A binding is `{"source": ..., "symbol": ..., "field"?: ..., ...params}`.
`field` plucks one key out of the source's data object — only valid where the
data is an object (marked below).

| source | extra params | data shape | useful `field` values |
|---|---|---|---|
| `quote` | — | object | `price`, `change`, `change_percent`, `volume` |
| `history` | `months` (int, default 6) | list of `{date, close}` — no `field` | — |
| `ohlcv` | `days` (int, default 365) | list of OHLCV rows — no `field` | — |
| `ma_200` | — | number — no `field` | — |
| `performance` | — | object | `one_day_return`, `one_week_return`, `one_month_return`, `three_month_return`, `six_month_return`, `ytd_return`, `one_year_return` |
| `fundamentals` | — | object | `company_name`, `sector`, `market_cap`, `enterprise_value`, `pe_ratio`, `ev_to_ebitda`, `ev_to_sales`, `roe`, `roa`, `current_ratio`, `free_cash_flow_yield`, `dividend_yield`, `beta` |
| `earnings` | — | object | `quarterly` (list of quarter rows) |
| `insider_trading` | — | list of trades — no `field` | — |

Pairing guidance: `quote` → quote_card; `history`/`ohlcv` → chart;
`fundamentals`/`performance` + `field` → metric_grid items;
`insider_trading` → table.

## Workflow (recurring / event-triggered re-runs)

A view may carry an optional `workflow` object that makes it re-runnable: a
headless agent turn driven by `workflow.prompt`. Add one whenever the user asks
for **recurring** or **event-triggered** research on the view (e.g. "refresh
after every earnings call", "summarize this every Monday").

```json
{
  "schema_version": 1,
  "title": "NVDA earnings watch",
  "subjects": ["NVDA"],
  "blocks": [ /* ... */ ],
  "workflow": {
    "prompt": "Search the web for the most recent {{subject}} earnings call transcript. Summarize revenue vs estimates, EPS, guidance, and top analyst Q&A themes, then update this view and save it.",
    "schedule": { "type": "event", "on": "earnings", "when": "next_morning" }
  }
}
```

- `prompt` (required) — the instruction for the re-run. To persist results the
  prompt must tell the agent to update and **save** the view.
- `schedule` (optional) — a **typed object**, not a free-form string. Its `type`
  is `recurring` (fixed cadence) or `event` (fires off a calendar event); see the
  tables below. Anything else fails save-validation. A workflow with no
  `schedule` is on-demand only (the `/run` endpoint below).
- `model` (optional) — a model id override for the run.
- `agent_slug`, `skill_slugs`, `custom_instruction_slugs` (optional) — persona
  selectors that rebuild the same agent a user would pick interactively. Left
  unset, they are **snapshotted from the authoring conversation** at save time,
  so a re-run reproduces the persona the view was composed under.
- `tools` (optional) — `{"allow": [...], "deny": [...]}` tool-policy overrides
  for the run. An `allow` lifts a runner-default deny (e.g. to let the run
  `run_script`); a user-config deny stays absolute; deny beats allow.

The view is also re-runnable on demand via `POST /api/files/views/{slug}/run`.

### Prompt tokens

Write **one** parameterized prompt instead of hardcoding a ticker, so the same
view template works per subject:

- `{{subject}}` → the view's first `subjects` entry (empty if none).
- `{{subjects}}` → all `subjects`, comma-joined.

Tokens are filled from the view's `subjects` at run time. A prompt with no
tokens passes through unchanged.

### Schedule (typed union)

`schedule` is a typed object; `type` picks the shape. Omit `schedule` for
on-demand-only. All times are 24-hour **ET** (`HH:MM`, DST-aware).

**`type: "recurring"`** — runs on a fixed cadence.

| field | applies to | values |
|---|---|---|
| `freq` (required) | all | `daily` · `weekly` · `monthly` · `quarterly` · `annual` |
| `time` (required) | all | `"HH:MM"` ET |
| `day_of_week` | weekly | `mon`…`sun` |
| `day_of_month` | monthly/quarterly/annual | `1`–`28` or `"last"` |
| `month` | annual | `1`–`12` |

`quarterly` anchors to Jan/Apr/Jul/Oct. `day_of_month` caps at 28 (use `"last"`
for month-end) so a schedule can't silently skip short months.

**`type: "event"`** — fires off the view's own `subjects` × calendar events.

| field | values |
|---|---|
| `on` (required) | `earnings` (only wired event type today) |
| `when` (required) | `same_day_evening` (post-close) · `next_morning` (pre-open) |

An event view fires once on a day when **any** of its `subjects` has an
`on`-matching event. Example: `{ "type": "event", "on": "earnings", "when":
"next_morning" }` runs the morning after any subject reports.

## Worked example

```json
{
  "schema_version": 1,
  "title": "NVDA at a glance",
  "subjects": ["NVDA"],
  "blocks": [
    {"kind": "markdown", "content": "## NVDA monitor\n\nPrice, trend, and valuation in one place."},
    {"kind": "quote_card", "binding": {"source": "quote", "symbol": "NVDA"}},
    {"kind": "chart", "binding": {"source": "history", "symbol": "NVDA", "months": 6}},
    {"kind": "metric_grid", "items": [
      {"label": "P/E", "binding": {"source": "fundamentals", "symbol": "NVDA", "field": "pe_ratio"}},
      {"label": "YTD", "binding": {"source": "performance", "symbol": "NVDA", "field": "ytd_return"}}
    ]}
  ]
}
```
