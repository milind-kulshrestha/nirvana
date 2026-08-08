# Unified Research → Views — subject-general, searchable, promotable notes

**Date:** 2026-08-08
**Epic:** #217 (Tool Rationalization) — the `workspace` story, reshaped.
**Supersedes:** the "research as a view template" framing in
`docs/plans/2026-08-04-tool-inventory-review.md` §4. Everything else in that
review (stocks, portfolio, removals) still stands.

## Why

Two file kinds cover overlapping ground, and neither delivers the target UX:
an agent that researches a **theme/topic/stock**, saves it for later, and can
**find past notes by subject** — with some notes promoted to **living dashboard
views** that refresh on a schedule.

- **`research`** (`backend/app/lib/files/research.py`) — **symbol-only**.
  `symbol_to_slug` (`:65`) requires a valid ticker; `_build` (`:161-166`)
  rejects any doc whose `symbol` ≠ slug; themes/indices raise `SlugError`
  ("equities focus v1"). No theme keying. Static. Lookup by-symbol or list-all
  — **no search**.
- **`views`** (`backend/app/lib/files/views.py`) — the superset already.
  Free-form slug, `subjects: list[str]` (`:84`, any strings), typed blocks
  (markdown prose + metric_grid/chart/table/quote_card, `:48`), live bindings,
  and `workflow` (`:89`, typed schedule per #176) = the living/breathing view.
  Lookup by-slug or list-all — **also no search**.
- Shared: only the metric item schema (`validate_metric_item`, imported at
  `views.py:42`).

Views already give ~80% of the vision (free-form subjects, prose, scheduled
refresh). The gaps are: research can't be keyed by theme; **nothing can be
searched by subject/tag**; and the two kinds are separate stores.

## Decisions (locked 2026-08-08)

- **D1 — one kind.** Research folds into `views`. A "research note" is a view
  with a markdown block, subjects/tags, and **no** `workflow`. A "living view"
  is the same doc **+ a** `workflow`. Promotion = attach a workflow.
- **D2 — under epic #217** as the `workspace` story (stretches the epic from
  tool-rationalization into a data-model change; accepted).
- **D3 — search v1 = subject + tag + title substring** over the in-memory note
  cache. Full-text over body deferred (YAGNI until the corpus is large).
  `# ponytail: linear scan of the in-memory cache; add an index if it outgrows memory.`
- **D4 — migration = dual-read + migrate-on-write.** The view loader reads
  legacy `~/.nirvana/research/*.md` as notes (composing each into a View at read
  time). The first `save` of a legacy note writes a `views/*.json` and drops the
  `.md`. No big-bang migration script. On a slug collision, the `.json` view is
  canonical.
- **D5 — no feature regression.** `/research`, `/research/:slug`, and the
  Watchlists `ResearchPanel` must keep working, reading from unified notes.

## Unified schema (`views/<slug>.json`)

Additive to today's `View` (`views.py:79-107`): `tags`, `conviction`,
`artifacts` are new and optional; everything else exists.

```jsonc
{
  "schema_version": 1,
  "slug":        "ai-datacenter-capex",   // free-form: symbol, theme, or topic
  "title":       "AI Datacenter Capex Cycle",
  "description": "…",
  "subjects":    ["NVDA", "AI infra"],     // SEARCH KEY — symbols and/or themes
  "tags":        ["capex", "semis"],       // NEW · SEARCH FACET (research had it; views didn't)
  "conviction":  "high",                   // NEW · optional (high|medium|low|none, from research)
  "blocks":      [ {"kind":"markdown","content":"## Thesis …"}, {"kind":"metric_grid","items":[…]} ],
  "artifacts":   [ {"name":"…","render_hint":"…"} ],  // NEW · optional (from research)
  "workflow":    null,                     // null = plain note. present = living dashboard view, scheduled (#176)
  "last_run":    null
}
```

- `conviction` reuses `research.CONVICTIONS`; `tags`/`artifacts` reuse
  research's validation shape. `metric_grid` items keep using the shared
  `validate_metric_item`.
- Symbol notes: `subjects: ["NVDA"]`, slug `nvda`. The old one-doc-per-symbol
  constraint becomes a **convention** for symbol notes (slug = `symbol_to_slug`),
  not a hard schema rule — theme notes have no symbol.

## research → View compose (build once, use twice)

A pure function `research_to_view(research) -> view_dict` maps a legacy research
doc onto the unified schema:

| research field | → view |
|---|---|
| `body` | `markdown` block |
| `metrics` | `metric_grid` block (shared item schema) |
| `artifacts` | `artifacts[]` + chart blocks |
| `symbol` | `subjects: [symbol]`, `slug = symbol_to_slug(symbol)` |
| `name` | `title` |
| `conviction`, `tags` | top-level `conviction`, `tags` |

Used by (a) **dual-read** of legacy `research/*.md` at load time and (b) the
`save` op's `template:"research"` path. One function, both callers.

## Search primitive (net-new)

`search_views(query: str, *, subjects: list[str] | None, tags: list[str] | None)
-> list[View]` — filters the in-memory view cache by case-insensitive substring
over `title` + `subjects` + `tags` (D3). Returns summaries. No body FTS in v1.

## Tool surface — `workspace` composite (via `register_domain`, #218)

Folds `save_view`/`get_view` + `save_research`/`get_research` into one tool.

| op | maps to | class |
|---|---|---|
| `save` | `save_view`; `template:"research"` composes via `research_to_view` | WRITE → Ask |
| `get` | `get_view` (by slug; omit → list summaries) | READ → Allow |
| `search` | `search_views` (subject/tag/title) — the vision's core | READ → Allow |

Promote-to-view = `save` carrying a `workflow`. No separate op. `dynamic_classification`:
`save` → WRITE, `get`/`search` → READ.

## Stories (sequential; all but 3a touch `build_builtin_registry`)

- **3a — notes data model (backend).** Extend `View` with `tags`/`conviction`/
  `artifacts`; add `research_to_view`; dual-read `research/*.md` + migrate-on-write;
  add `search_views`. Keep the existing `save_view`/`get_view`/`save_research`/
  `get_research` handlers working against the extended schema. Files layer only —
  no registry edit, so it can land in parallel with `stocks`/`portfolio`. TDD.
- **3b — `workspace` composite (agent tool).** `register_domain` `workspace`
  with `save`/`get`/`search`; remove the 4 legacy tuples from `tool_specs`
  (`builtin_tools.py:1596-1637`); parity test. **Depends on 3a**; merges after
  `stocks`/`portfolio` (shared registry region).
- **3c — frontend, no regression (D5).** `/research` index + `/research/:slug`
  viewer (`App.jsx:147-148`) + Watchlists `ResearchPanel` (`WatchlistsNew.jsx:567`)
  read unified notes. Either keep the routes (filtered to notes with a symbol
  subject) or redirect into the views browser. Depends on 3a. TDD (extend
  `ResearchIndex.test.jsx`).

## Non-goals (YAGNI)

- Full-text search over note bodies (D3 defers).
- A big-bang migration script (D4 defers to migrate-on-write).
- Reworking the `workflow`/schedule model — reuse #176 as-is.

## Anchors

- research loader — `backend/app/lib/files/research.py` (`symbol_to_slug:65`,
  `validate_metric_item:82`, `Research:108`, `save_research:309`, `get_research:284`)
- views loader — `backend/app/lib/files/views.py` (`View:79`, `subjects:84`,
  `workflow:89`, `BLOCK_KINDS:48`, `list_views:602`, schedule validation `:306`)
- agent handlers — `builtin_tools.py` (`save_research:928`, `get_research:986`,
  `save_view:1028`, `get_view:1064`)
- registry — `builtin_tools.py` (`register_domain:1346`, `build_builtin_registry:1443`,
  watchlist precedent `:1681`, shared `tool_specs:1454-1659`)
- frontend — `App.jsx:147-148`, `WatchlistsNew.jsx:567`, `ResearchIndex.test.jsx`
