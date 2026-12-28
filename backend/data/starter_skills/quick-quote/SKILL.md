---
name: Quick quote
description: Fastest path from "what's X at" to a single-line answer. Use only when a user explicitly asks for a formatted one-line stock quote check.
---

## Workflow

One tool call, one-line answer. Do not over-engineer.

### 1. Pull

`stocks(operation="quote", symbol)` — returns `price`, `change`, `change_percent`, `volume`, `ma_200`, and `meta.as_of`.

### 2. Format

```
{SYMBOL}: ${price} ({change_percent:+.2f}% today) — vol {volume}, 200DMA ${ma_200}.
Source: {meta.source}, as of {meta.as_of} (~15-min delayed).
```

Only include fields returned in the payload — never guess `market_cap` or other unreturned metrics.

### 3. If the user asked something else in the same breath

(e.g. "what's AAPL at and what's its P/E?"):

- One additional tool call max (e.g. `stocks(operation="metrics", symbol, sections=["valuation"])`).
- Still keep the answer in 2 lines.

### 4. If the symbol returns an error or empty envelope

Say: "{SYMBOL} not found — check ticker?" and stop.

## What not to do

- Do not pull history, fundamentals, or insider data unless asked.
- Do not editorialize ("this looks like a good entry…").
- Do not call this skill recursively into other skills.
