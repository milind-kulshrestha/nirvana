---
name: nirvana-debugging-playbook
description: Use when investigating any Nirvana bug or unexpected behavior — blank data, agent misbehavior, blocked tools, stale prices, missing UI updates — before proposing a fix. Maps symptoms to evidence sources and first places to look.
---

# Nirvana Debugging Playbook

Evidence before edits. Root-cause in code (cite `path:line`) before filing or
fixing, and the first code change is a failing regression test.
(Process discipline: superpowers:systematic-debugging.)

## Evidence sources, in order

1. **Turn logs** `~/.nirvana/logs/{conversation_id}.jsonl` — full LLM
   responses, tool outputs, permission decisions, context events. Default
   `log_level` is `detailed`; tests redirect via `NIRVANA_LOGS_DIR`
   (`backend/app/lib/agent/turn_logger.py`).
2. **Scratchpad** `~/.nirvana/scratchpad/conv_{id}.jsonl` — what the agent
   actually "remembers" right now.
3. **Envelope meta** — every market-data result carries `meta.error` /
   `meta.error_class` / staleness. A "missing" number is usually a failure
   envelope (`data=None`), not an exception.
4. **StateLog** table — audit trail of every mutation.
5. Backend uvicorn output and browser console last, not first.

## Symptom → first look

| Symptom | Look at |
|---------|---------|
| Quote/fundamentals blank or `—` | Failure envelope: `meta.error_class` in the turn log; chain exhaustion in `market_data._walk_chain` |
| Agent tool "did nothing" | Permission decision in the turn log — it resolved to `Ask`/`Deny` (`app/lib/agent/permissions.py`) |
| Agent "forgot" earlier results | Compaction fired — context events in the turn log; Tier 2 keeps only the 2 newest tool results |
| Data stale or wrong after refresh | TTL constants at the top of `market_data.py`; DuckDB cache `~/.nirvana/market_data.duckdb` |
| Frontend can't reach backend | `API_BASE` is hardcoded `http://localhost:6900` (`frontend/src/config.js`) — dev backend must run there |
| Works on SQLite, fails on Postgres (or vice versa) | Ungated mode-specific logic — audit `settings.is_sqlite` gates |
| Tests pollute real data / DB "locked" | Test touching real `~/.nirvana` instead of tmp dirs / env redirects |

## Rules

- Never trust an issue note's description over the code — open the code path
  it names first; notes routinely describe last month's behavior.
- Reproduce with a failing pytest/Vitest test before fixing; that test ships
  with the fix so the failure class can't silently return.
- Fix in the shared function all callers route through, not in the one call
  site the ticket happened to name.
- Backend tests run on SQLite with the repo-root venv (`../.venv` from
  `backend/`) — never a Postgres test URL.
