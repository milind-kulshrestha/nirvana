# Engineering Principles (Charter)

The cross-cutting principles every layer of Nirvana inherits. Per-layer guides
(backend, DB, UI, agent tools, storage) refine these; they never contradict
them. Each principle is anchored to the code that enforces it — when the code
moves, update the anchor.

> Voice for all contributing docs: describe the stack as it **is**, not as a
> generic tutorial would. If a convention isn't true in `main`, it doesn't
> belong here.

## 1. Dual-mode is non-negotiable

Every code path must work in both run modes. SQLite single-user is the default;
Postgres is the cloud/multi-user mode — not the baseline.

- Mode is derived, never hardcoded: `Settings.is_sqlite` (`app/config.py:47`)
  keys off the resolved `DATABASE_URL` (`app/config.py:38`).
- Gate SQLite-only logic (WAL/FK pragmas, auto-created DB) on `settings.is_sqlite`.
- Tests run against SQLite — never a Postgres test URL.

## 2. Config resolution order: env → config.json → default

Never hardcode keys or read env vars ad hoc deep in the stack.

- Order is **env var → `~/.nirvana/config.json` (via `config_manager`) → default**,
  e.g. `app/config.py:39` (env first) then `app/config.py:56`
  (`config_manager.get("anthropic_api_key", "")`).
- Add new settings as `Settings` properties that follow this order.

## 3. Single-point envelope wrapping

All provider/market-data results are wrapped exactly once, at the orchestrator.

- The single wrap point is `app/lib/market_data.py` (invariant stated at
  `app/lib/market_data.py:9`); it calls `wrap_market_result`
  (`app/lib/agent/market_envelope.py`).
- Agent tools and routes **consume** envelopes — they must never call
  `wrap_market_result` themselves.

## 4. Mutations ride the permission pipeline + StateLog

State-changing and external actions are gated and audited.

- Permissions are a `Allow | Deny | Ask` decision (`app/lib/agent/permissions.py:18`)
  resolved by `resolve()` (`app/lib/agent/permissions.py:63`). Destructive /
  external tools require `Ask`.
- Mutations record a `StateLog` entry (`app/models/state_log.py:8`).

## 5. The scratchpad is the agent's working memory

The agent's working state is the per-conversation scratchpad, not the message
list.

- Append-only JSONL at `~/.nirvana/scratchpad/conv_{id}.jsonl`
  (`app/lib/agent/scratchpad.py:43`).

## 6. TDD, always

Failing test first (RED) → minimal code to pass (GREEN) → refactor. For a bug,
the first move is a failing regression test that reproduces it. All tests pass
before commit. Backend: venv `pytest` (SQLite). Frontend: Vitest + happy-dom.

## 7. Honor the theme system

Use shadcn semantic tokens (`bg-background`, `bg-card`, `text-foreground`,
`text-muted-foreground`, `border-border`, `text-primary`, `text-success`,
`text-destructive`). No hardcoded hex/gray. For canvas/SVG that needs concrete
colors, resolve from CSS vars at render time. App accent is Apple-blue
`primary`. See `docs/design/DESIGN_GUIDE.md`.

## 8. One issue, one branch, one PR

Keep the diff scoped to the linked issue — no "while I'm here" extras.
Root-cause in the code (cite `path:line`) before filing or implementing; never
trust a note's description over what the code shows.

---

See [`_TEMPLATE.md`](./_TEMPLATE.md) for the layout every per-layer guide follows.
