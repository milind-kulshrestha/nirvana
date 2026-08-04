---
name: nirvana-non-negotiables
description: Use before committing, opening a PR, or whenever tempted to cut scope, skip a test, restyle a feature away, or slip in a "while I'm here" change in Nirvana. The gate every change must pass to merge.
---

# Nirvana Non-Negotiables

If you can't check every box, stop and fix the change — don't argue the box.

## The gate

- [ ] **No capability lost.** Restyle = change look, not capability. Anything
      removed or degraded was listed and explicitly approved *before* the work.
- [ ] **TDD happened.** A failing test existed before the implementation; for
      a bug, it's a regression test reproducing the failure. All tests green
      before every commit.
- [ ] **One issue, one branch, one PR.** Diff scoped to the linked issue
      (`Closes #N`); no drive-by extras.
- [ ] **Dual-mode.** Works under SQLite single-user AND Postgres; SQLite-only
      logic gated on `settings.is_sqlite`.
- [ ] **Contracts intact.** No `wrap_market_result` outside `market_data.py`;
      config via env → `config.json` → default; mutations ride the permission
      pipeline + StateLog, destructive ⇒ `Ask`.
      (Details: nirvana-architecture-contracts skill.)
- [ ] **Theme tokens.** No hardcoded hex/gray; amber accent with dark ink;
      numbers through `format.js`; motion policy respected.
      (Details: nirvana-frontend-design skill.)
- [ ] **Grounded.** The fix traces to a root cause with `path:line`; any issue
      note's claims were verified against the code, not taken on faith.

## Rationalizations that don't fly

| Excuse | Reality |
|--------|---------|
| "Nobody uses that feature" | Not your call — ask before dropping anything. |
| "I'll add the test after" | A test written after passes trivially and proves nothing. RED first. |
| "It only runs in desktop mode anyway" | Both modes, always; gate it, don't assume. |
| "It's a tiny tweak, no issue needed" | Every change rides the /flow loop and links an issue. |
| "The theme doesn't have this shade" | Extend the theme tokens; never inline a hex. |
| "The note says the bug is in X" | Notes describe symptoms, often stale. Open X and verify before touching it. |

## Red flags — stop and re-check

Deleting a component while "restyling" · a mutation tool without `StateLog` ·
a new `#`-hex in JSX · `git push` with a red test · a diff touching files the
issue never mentioned.
