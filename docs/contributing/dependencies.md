# Dependency Standards

> Per-layer guide for pinned dependencies. Refines the
> [charter](./engineering-principles.md) — never contradicts it. Ground every
> claim in `path:line`.

## Scope

How Python dependencies are pinned, resolved, and upgraded so that local dev,
CI, Docker, and the Tauri desktop sidecar all run the same reviewed versions.
The dependency list lives in `backend/requirements.txt`; the resolved-version
diagnostic lives in `app/lib/diagnostics.py`.

## Inherited principles

- **Principle 2 (config resolution order)** does not apply to the version
  diagnostic — it reads installed-package metadata only, never
  `config_manager` / env vars / API keys, so it cannot leak secrets
  (`app/lib/diagnostics.py:41`).
- **Principle 6 (TDD)** — a dependency change is not merged until the
  compatibility suite stays green.
- **Principle 8 (one issue, one branch, one PR)** — a version bump is its own
  PR, not a rider on an unrelated change.

## Conventions

- **Exact-pin reviewed dependencies.** LiteLLM is pinned to a reviewed version
  with an exact `==` constraint — never an unbounded `>=` range and never a
  floating `latest` (`backend/requirements.txt:43`). The pin mirrors the
  constant `PINNED_LITELLM_VERSION` (`app/lib/diagnostics.py:25`); a test
  guards the drift between the two
  (`tests/test_harness_litellm.py::test_requirements_litellm_pin_matches_diagnostics_constant`).
- **One install source for every surface.** Local dev installs from
  `backend/requirements.txt` into the project venv; the Docker image
  `pip install -r requirements.txt` (`backend/Dockerfile:7`); the Tauri
  sidecar spawns that same project venv (`frontend/src-tauri/src/lib.rs:13`).
  Because the constraint is exact, every surface resolves the same version with
  no lockfile generation step.
- **Resolved version is observable.** Startup prints the resolved LiteLLM
  version against the pin (`app/main.py:78`), and
  `GET /api/diagnostics/versions` exposes it for debugging
  (`app/routes/diagnostics.py:18`). Both report version strings only.

## Doing the common thing — upgrade a pinned dependency

1. File or pick the issue the upgrade addresses (a compat fix, a CVE, a needed
   API). One issue, one branch, one PR.
2. Read the candidate release notes for normalization/behavior changes in the
   surfaces the harness depends on (streamed usage chunks,
   `_hidden_params.response_cost`, finish reasons, tool-call fragment shapes,
   exception classes).
3. Bump the exact pin in `backend/requirements.txt` **and** the matching
   constant in `app/lib/diagnostics.py`. The drift-guard test fails if only one
   moves.
4. Install the new version into your venv and run the compatibility suite:
   ```bash
   cd backend && SINGLE_USER_MODE=true python -m pytest tests/test_harness_litellm.py
   ```
5. Run the full backend suite, then the rest of the verification loop.
6. Note the version change and the release-note review in the PR body.

## Anti-patterns

- **Floating `latest` / unbounded `>=`** — fresh installs and desktop bundles
  silently resolve materially different behavior with no repository change
  (the original #238 problem). Exact-pin instead.
- **Bumping the pin without the constant** (or vice versa) — the diagnostic and
  the install source disagree. The drift-guard test catches this.
- **Reading config in the diagnostic** — `app/lib/diagnostics.py` must stay
  free of `config_manager` / `Settings` / API-key access so the debug endpoint
  can never leak secrets.
- **A "while I'm here" version bump** — upgrades are deliberate, reviewed PRs,
  not riders on unrelated changes (charter principle 8).

## Tests

The LiteLLM compatibility suite is
`tests/test_harness_litellm.py` (header at `tests/test_harness_litellm.py:779`).
It is the gate a LiteLLM upgrade must pass:

- `test_compat_stream_chunk_matrix` — usage-only chunks with empty `choices`,
  `_hidden_params.response_cost` (present and zero), text streaming,
  mid-stream empty choices, terminal and native finish reasons.
- `test_compat_fragmented_parallel_tool_calls_reassemble` — parallel tool
  calls fragmented across chunks reassemble by `index`.
- `test_compat_representative_exceptions_surface_as_error` — representative
  LiteLLM exception classes surface as typed error events, never crash the
  loop.
- `test_installed_litellm_matches_pinned_version` /
  `test_requirements_litellm_pin_matches_diagnostics_constant` — the installed
  version equals the pin, and the pin equals the diagnostics constant.
- `test_diagnostics_versions_endpoint_reports_litellm_without_secrets` — the
  debug endpoint reports the resolved version and nothing else.

Run them with `cd backend && SINGLE_USER_MODE=true python -m pytest
tests/test_harness_litellm.py` (venv, SQLite — no Docker).
