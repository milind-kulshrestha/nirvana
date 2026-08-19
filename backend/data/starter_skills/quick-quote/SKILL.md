---
name: Quick quote
description: Fastest path from "what's X at" to a single-line answer. Use when the user asks for a price or one-line stock check.
---

## Workflow

One tool call, one-line answer. Do not over-engineer.

### 1. Pull

`stocks(operation="quote", symbol)`.

### 2. Format

```
{SYMBOL}: ${price} ({change_pct:+.2f}% today) — vol {volume}, market cap ${cap}.
Source: yfinance, {minutes-old} delayed.
```

### 3. If the user asked something else in the same breath

(e.g. "what's AAPL at and where's its MA200?"):

- One additional tool call max.
- Still keep the answer in 2 lines.

### 4. If the symbol returns an empty envelope

Say: "{SYMBOL} not found — check ticker?" and stop.

## What not to do

- Do not pull history, fundamentals, or insider data unless asked.
- Do not editorialize ("this looks like a good entry…").
- Do not call this skill recursively into other skills.
