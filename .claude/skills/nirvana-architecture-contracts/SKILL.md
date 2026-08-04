---
name: nirvana-architecture-contracts
description: Use when writing or reviewing any Nirvana backend code — routes, agent tools, providers, config, DB logic — or when unsure where a new capability belongs. Covers the invariants that break silently when violated (envelope wrapping, dual-mode DB, config resolution, permission pipeline, scratchpad).
---

# Nirvana Architecture Contracts

Six invariants. Violating any of them usually still "works" on your machine and
breaks in the other run mode, inside the agent, or in the audit trail. Anchors
point at real code — if code and this doc diverge, the code wins; fix this doc.

## The contracts

| # | Contract | Anchor |
|---|----------|--------|
| 1 | **Dual-mode**: every code path works on SQLite AND Postgres | `backend/app/config.py` (`Settings.is_sqlite`) |
| 2 | **Config resolution**: env var → `~/.nirvana/config.json` (`config_manager.get`) → default. Never `os.environ` deep in the stack, never a hardcoded key | `backend/app/config.py` |
| 3 | **Envelopes wrap once**, in the orchestrator. Tools/routes consume `{"data": …, "meta": …}` — never call `wrap_market_result` | `backend/app/lib/market_data.py:1-10` |
| 4 | **Mutations ride permissions** (`Allow \| Deny \| Ask`) and write a `StateLog` row. Destructive/external ⇒ `Ask` | `backend/app/lib/agent/permissions.py` (`resolve()`), `backend/app/models/state_log.py` |
| 5 | **Scratchpad is the agent's working memory**, not the message list. Append-only JSONL | `backend/app/lib/agent/scratchpad.py`, `~/.nirvana/scratchpad/conv_{id}.jsonl` |
| 6 | **Providers are op-keyed chains**; the orchestrator walks the chain, callers never touch providers directly | `backend/app/lib/providers/registry.py` (`OPS`, `DEFAULT_CHAINS`) |

## Recipes

**New agent tool** → `app/lib/agent/builtin_tools.py` via `build_builtin_registry()`.
Get market data by calling `market_data.*` (already enveloped). Classify it
honestly: READ auto-allows; WRITE/DESTRUCTIVE resolves to `Ask`. Resolution
order in `permissions.resolve()`: config deny > config allow > `propose_action`
> classification default.

**New market-data op** → provider method + `OPS`/`DEFAULT_CHAINS` entry in
`registry.py` + one orchestrator function in `market_data.py` with a TTL
constant. That function is the ONLY place wrapping happens.

**New setting** → a `Settings` property following env → `config_manager` →
default. Nothing else, nowhere else.

**New route** → mount in `app/main.py`; consume envelopes; check `meta.error`
before touching `data`.

**DB change** → must work in both modes. SQLite-only behavior (pragmas,
auto-create) gated on `settings.is_sqlite`. Cloud mode needs an Alembic
migration; single-user SQLite auto-creates.

## Red flags in review — reject on sight

- `wrap_market_result` imported anywhere except `market_data.py`.
- `os.environ[...]` or an API-key literal outside `config.py` / `config_manager`.
- A mutating tool classified READ, or a mutation with no `StateLog` entry.
- Postgres-isms or SQLite pragma assumptions in shared code paths.

Read `docs/Harness/index.md` before touching `app/lib/agent/`. Full route /
model / component inventory: `.codesight/CODESIGHT.md`.
