---
name: View authoring
description: Authoritative schema for composing saved dashboard views — block kinds, live binding sources, and slug rules. Load before any save_view call.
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
- `save_view` overwrites the slug — `get_view` first when editing.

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

### compute (reserved)
Accepted on save, renders an inert placeholder, never executes. Avoid unless
asked to stub future computation.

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
    "schedule": "0 22 * * 1-5"
  }
}
```

- `prompt` (required) — the instruction for the re-run. To persist results the
  prompt must tell the agent to update and **save** the view.
- `schedule` (optional) — a cron string that drives scheduled re-runs.
- `model` (optional) — a model id override for the run.
- (Advanced) `agent_slug`, `skill_slugs`, `custom_instruction_slugs` — persona
  selectors that rebuild the same agent a user would pick interactively.

The view is also re-runnable on demand via `POST /api/files/views/{slug}/run`.

### Prompt tokens

Write **one** parameterized prompt instead of hardcoding a ticker, so the same
view template works per subject:

- `{{subject}}` → the view's first `subjects` entry (empty if none).
- `{{subjects}}` → all `subjects`, comma-joined.

Tokens are filled from the view's `subjects` at run time. A prompt with no
tokens passes through unchanged.

### Cron schedule guidance

| Cadence | Cron | When |
|---|---|---|
| Weekday market close | `0 16 * * 1-5` | daily end-of-session refresh |
| Weekday post-earnings | `0 22 * * 1-5` | evening after earnings drop |
| Weekly | `0 9 * * 1` | Monday-morning digest |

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
