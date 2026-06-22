# Auto-Documentation Protocol

Run after completing a slice of work (typically the `review`->`ship` stretch of
`/flow`). Keeps the docs and the machine-readable context map honest.

## 1. Regenerate the context map (`.codesight/`)

`.codesight/` is the auto-generated source of truth CLAUDE.md tells every
session to read first. Stale codesight = every future session starts wrong.
Regenerate it when routes, schema, components, or the dependency graph changed:

```bash
codesight . 2>/dev/null || npx --yes codesight . 2>/dev/null \
  || echo "codesight CLI not found - regenerate manually (Houseofmvps/codesight)"
```

Then sanity-check the diff: `git diff --stat .codesight/`. If routes/schema
counts moved, that's expected; a wholesale rewrite usually means config drift -
inspect before committing.

## 2. Update project documentation

- **docs/project/changelog.md** - add a dated entry: what changed and why,
  referencing the issue/PR number (`#N`).
- **docs/project/status.md** - mark completed tasks, update progress, move the
  "next" pointer.

## 3. Update reference documentation (only if it changed)

- **docs/reference/architecture/** - new modules or architecture changes.
- **docs/reference/external/** - new/changed API integrations.
- **docs/getting-started/** - setup or workflow changes.
- **docs/Harness/index.md** - any change under `app/lib/agent/`.

## 4. Update guides (if applicable)

- **docs/guides/authentication.md** - auth flow changes.
- **docs/guides/database-setup.md** - schema or migration changes.

## 5. Session summary

- What was accomplished (link the issue/PR).
- What's next.
- Decisions made or trade-offs taken.
- Documentation files touched.

## Scope rule

Document what *changed*, grounded in the diff - do not rewrite untouched docs or
restate what `.codesight/` already captures. Only touch the sections above whose
underlying code actually moved this session.

Then ask: "Commit these documentation updates?" (docs commits are separate from
feature commits.)
