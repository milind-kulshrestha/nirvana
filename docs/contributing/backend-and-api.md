# Backend & API-Route Standards

> Per-layer guide. Refines the [charter](./engineering-principles.md) for the
> FastAPI backend — never contradicts it. Every claim is anchored to `path:line`;
> when the code moves, update the anchor.

## Scope

The FastAPI backend that serves the desktop sidecar and cloud API. Code lives
under `backend/app/`:

- `app/main.py` — the app object, CORS, router mounting, startup/shutdown hooks.
- `app/routes/` — one module per resource (`watchlists.py`, `securities.py`,
  `chat.py`, …); each exposes an `APIRouter`.
- `app/services/` — request-scoped orchestration that spans models and the agent
  (`chat_service.py`, `action_executor.py`).
- `app/lib/` — provider-agnostic business logic and the market-data orchestrator
  (`app/lib/market_data.py`).
- `app/config.py` + `app/database.py` — run-mode resolution, engine, sessions.

This guide covers how to add and structure a route. It does **not** cover adding
an agent tool (see the agent-tool guide, #54) or a DB migration (#52).

## Inherited principles

These charter principles bite hardest in the backend:

- **[1 — Dual-mode is non-negotiable](./engineering-principles.md#1-dual-mode-is-non-negotiable).**
  Every route must work under SQLite single-user and Postgres multi-user. Mode is
  derived from `Settings.is_sqlite` (`app/config.py:47`), never branched on
  ad hoc. Auth itself is mode-gated — see [Conventions](#mode--auth-gating).
- **[2 — Config resolution order](./engineering-principles.md#2-config-resolution-order-env--configjson--default).**
  Routes read settings through the `settings` singleton (`app/config.py:98`), not
  `os.getenv` inline.
- **[3 — Single-point envelope wrapping](./engineering-principles.md#3-single-point-envelope-wrapping).**
  Routes **consume** market-data envelopes from `app/lib/market_data.py`; they
  never call `wrap_market_result` themselves. See [the envelope rule](#consume-envelopes-never-wrap).
- **[4 — Mutations ride the permission pipeline + StateLog](./engineering-principles.md#4-mutations-ride-the-permission-pipeline--statelog).**
  Agent-initiated state changes flow through `app/services/action_executor.py`,
  not raw route handlers.

## Conventions

### Mount every router in `app/main.py`

A route is invisible until its router is included. Each module defines a
module-level `router = APIRouter()` (`app/routes/watchlists.py:16`) and is mounted
once in `app/main.py` with an `/api/...` prefix and a tag:

```python
app.include_router(watchlists.router, prefix="/api/watchlists", tags=["Watchlists"])
```

(`app/main.py:35`). The handler paths are relative to that prefix — `@router.get("")`
(`app/routes/watchlists.py:45`) becomes `GET /api/watchlists`. Import the new
module in the `from app.routes import ...` block at the top of `main.py`
(`app/main.py:7`) and add the `include_router` line next to its siblings
(`app/main.py:34`). The only handlers defined directly on `app` are `/`
(`app/main.py:122`) and `/health` (`app/main.py:132`).

### Request/response shapes are Pydantic models

Declare a `BaseModel` per request body and a `response_model` per handler — see
the `CreateWatchlistRequest` / `WatchlistResponse` pair
(`app/routes/watchlists.py:20`, `app/routes/watchlists.py:24`) wired into
`@router.post("", response_model=WatchlistResponse, status_code=201)`
(`app/routes/watchlists.py:81`). Pydantic validates input and shapes output; do
not hand-roll dict validation in the handler.

### Inject dependencies, don't construct them

The DB session comes from the `get_db` generator dependency
(`app/database.py:107`) via `db: Session = Depends(get_db)`
(`app/routes/watchlists.py:47`). The session is opened and closed per request —
never instantiate `SessionLocal` inside a handler.

### Mode & auth gating

User identity comes from the `get_current_user` dependency
(`app/routes/auth.py:37`), injected as
`current_user: User = Depends(get_current_user)` (`app/routes/watchlists.py:47`).
That single dependency encapsulates the run-mode split: in `SINGLE_USER_MODE` it
returns the auto-provisioned `local@nirvana.app` user and skips auth entirely
(`app/routes/auth.py:42`); otherwise it validates the session cookie and raises
`401` on a missing or invalid session (`app/routes/auth.py:54`). User-scoped
routes therefore filter by `current_user.id` (`app/routes/watchlists.py:68`) and
get correct behaviour in both modes for free. Public, non-user data (market
quotes) omits the dependency — `securities.py` has no `get_current_user` and is
read-only (`app/routes/securities.py:66`).

### Consume envelopes, never wrap

All market data flows through `app/lib/market_data.py`, which wraps every
provider result into an envelope exactly once — the invariant is stated at the
top of the module (`app/lib/market_data.py:9`). A route calls a `market_data.*`
function and inspects the returned envelope: success is `env["data"] is not None`;
failure carries `env["meta"]["error"]` / `env["meta"]["error_class"]`. The
canonical pattern is `securities.py`, which fetches a quote and unwraps it
(`app/routes/securities.py:81`) using the local `_envelope_data_or_none` helper
(`app/routes/securities.py:56`). Routes must **never** import or call
`wrap_market_result` — wrapping is the orchestrator's job alone.

### Error handling: raise `HTTPException`

Signal client-visible failures by raising `fastapi.HTTPException` with a status
code and `detail` string — `404` for a missing resource
(`app/routes/watchlists.py:142`), `400` for a bad request such as a duplicate
(`app/routes/watchlists.py:274`). A failed market-data envelope maps to an HTTP
error at the route boundary: a `SymbolNotFoundError` envelope becomes a `404`
(`app/routes/securities.py:86`). Do not return ad-hoc `{"error": ...}` dicts with
a `200`.

### Where business logic belongs: `lib/` vs `services/` vs `routes/`

- **`routes/`** is the thin HTTP edge: parse the request, inject deps, call down,
  shape the response, translate errors to `HTTPException`. Simple CRUD on a model
  can live inline in the handler (`app/routes/watchlists.py:60`).
- **`services/`** holds request-scoped orchestration that coordinates models, the
  agent, and persistence. The chat route constructs a `ChatService(db, current_user.id)`
  (`app/routes/chat.py:62`) and delegates; the service owns conversation
  management (`app/services/chat_service.py:20`). Reach for a service when a route
  would otherwise stitch together several models plus the agent harness.
- **`lib/`** holds provider-agnostic, reusable logic with no request context —
  the market-data orchestrator (`app/lib/market_data.py`), validators
  (`app/routes/watchlists.py:14` imports from `app.lib.validators`), auth
  primitives (`app/lib/auth.py`). `lib/` never imports from `routes/`.

The dependency direction is one-way: `routes/` → `services/` → `lib/`. A `lib`
or `service` module importing a route handler is a layering violation.

## Doing the common thing

Adding a route to an existing resource (e.g. `GET /api/watchlists/{id}/items`):

1. **Open the resource module** in `app/routes/` (or create one and mount it —
   see [the mounting convention](#mount-every-router-in-appmainpy)).
2. **Define Pydantic models** for any request body and the `response_model`
   (`app/routes/watchlists.py:39`).
3. **Write the handler** on the module's `router`, injecting `get_db` and, if the
   data is user-scoped, `get_current_user`
   (`app/routes/watchlists.py:46`).
4. **Filter user-scoped queries by `current_user.id`**
   (`app/routes/watchlists.py:68`) so both run modes behave.
5. **For market data, call `market_data.*` and unwrap the envelope** — never
   wrap (`app/routes/securities.py:81`).
6. **Raise `HTTPException` for client-visible failures**
   (`app/routes/watchlists.py:142`).
7. **If the handler grows past simple CRUD**, push the orchestration into a
   `services/` class and keep the route thin (`app/routes/chat.py:62`).
8. **Write the test first** (charter principle 6) — see [Tests](#tests).

## Anti-patterns

- **Defining a router but forgetting to mount it.** No `include_router` line in
  `app/main.py:34` means the route 404s. Violates the mounting convention.
- **Calling `wrap_market_result` in a route.** Double-wraps the envelope and
  breaks the single-point invariant (charter principle 3,
  `app/lib/market_data.py:9`). Consume `env["data"]` / `env["meta"]` instead.
- **Branching on `SINGLE_USER_MODE` inside a handler.** Mode handling belongs in
  `get_current_user` (`app/routes/auth.py:42`) and `Settings.is_sqlite`
  (`app/config.py:47`), not scattered through routes. Violates principle 1.
- **Reading `os.getenv` in a route.** Go through the `settings` singleton
  (`app/config.py:98`) so config resolution order holds (principle 2).
- **Returning `{"error": ...}` with a `200`.** Raise `HTTPException`
  (`app/routes/watchlists.py:142`) so clients see the right status.
- **Forgetting `current_user.id` in a user-scoped query.** Leaks another user's
  rows in multi-user mode even though single-user mode looks fine.
- **Business logic creeping into the route.** Multi-model + agent orchestration
  belongs in `services/` (`app/services/chat_service.py:20`); reusable, context-
  free logic belongs in `lib/`.

## Tests

Backend tests run in the repo venv against SQLite — no Docker (charter principle
6; see [testing.md](./testing.md)). Routes are exercised through FastAPI's
`TestClient`, and market-data calls are mocked at the provider boundary so the
test asserts on the envelope, not the network:

```bash
# from backend/
SINGLE_USER_MODE=true pytest -q
pytest tests/test_securities.py        # single route module
```

A good route test arranges a mocked provider, acts via `TestClient`, and asserts
on status code + response shape. For market-data routes, patch the provider and
assert on the wrapped envelope — see the mocking recipe in
[testing.md](./testing.md#mocking-external-apis). Representative suites live in
`backend/tests/` (e.g. `test_watchlists.py`, `test_securities.py`).
