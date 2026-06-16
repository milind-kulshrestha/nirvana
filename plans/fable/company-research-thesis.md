# Company Research & Thesis System

Add a per-company research file system (`~/.nirvana/research/`) with agent-driven thesis generation, custom metric tracking, and a new "Research" tab on the watchlist dashboard.

## Context

- **Issue #18** touches on rich agent output / artifacts — this feature is adjacent (structured research output).
- Existing infra: `~/.nirvana/` file kinds (agents, skills, custom-instructions, mcp-servers), files routes with CRUD + raw text, agent tools (`export_report`, `web_search`, market data), watchlist dashboard with chart/fundamentals/earnings/insiders tabs.

## File Format

Each company gets one markdown file at `~/.nirvana/research/{symbol}.md`:

```markdown
---
symbol: AAPL
name: Apple Inc.
conviction: high          # high | medium | low | none
last_updated: 2026-06-11
metrics:
  - label: Services Revenue Growth
    value: "14.2%"
    trend: up              # up | down | flat
  - label: Gross Margin
    value: "46.6%"
    trend: up
  - label: Installed Base
    value: "2.2B devices"
    trend: up
tags: [mega-cap, consumer-tech, services-transition]
---

## Investment Thesis

Apple's services flywheel continues to compound...

## Key Metrics Rationale

Why these metrics matter for Apple specifically...

## Earnings Call Insights

### Q2 2026 (most recent)
- Management commentary highlights...
- Q&A takeaways...

## Risks
- ...
```

## Implementation Plan

### Phase 1: Backend — Research File Kind (~1 day)

1. **`backend/app/lib/files/research.py`** — new file kind module
   - `Research` dataclass: slug, symbol, name, conviction, metrics (list of dicts), tags, last_updated, body, path
   - `list_research()`, `load_strict(slug)`, `save_research(slug, meta, body)`, `delete_research(slug)`, `read_text(slug)`, `save_text(slug, text)`
   - `get_by_symbol(symbol)` — lookup by symbol (slug = lowercased symbol)
   - Frontmatter validation: require `symbol`, validate `conviction` enum, validate `metrics` shape
   - Cache with fingerprint invalidation (same pattern as agents/skills)

2. **Update `backend/app/lib/files/base.py`**
   - Add `"research"` to `FileKind` literal and `KINDS` tuple
   - Add path mapping in `slug_path()` (flat `.md` files like agents)

3. **Update `backend/app/lib/files/__init__.py`** — export new kind

4. **Update `backend/app/routes/files.py`**
   - Add `"research"` to `_KINDS` set
   - Add `ResearchWriteRequest` schema
   - Add dispatch cases in `_list_for_kind`, `_read_one`, `_write`, `_delete`
   - New endpoint: `GET /api/files/research/by-symbol/{symbol}` — convenience lookup for dashboard

### Phase 2: Agent Tools (~0.5 day)

5. **New tool: `save_research`** in `builtin_tools.py`
   - Input: `symbol`, `name`, `conviction`, `metrics` (array), `tags` (array), `thesis` (string body)
   - Writes `~/.nirvana/research/{symbol-lower}.md` via the research lib
   - Returns the saved research summary

6. **New tool: `get_research`** in `builtin_tools.py`
   - Input: `symbol`
   - Returns existing research frontmatter + body, or "no research found"
   - Agent uses this to read before updating

7. **Register both tools** in `build_builtin_registry()` + add to `TOOL_DEFINITIONS`
   - `save_research` → WRITE classification
   - `get_research` → READ classification

### Phase 3: Research Skill (~0.5 day)

8. **Create `~/.nirvana/skills/earnings-analysis/SKILL.md`** (seed skill)
   - Structured workflow for analyzing a company:
     1. Gather fundamentals (use `get_quote`, market data tools)
     2. Web search for recent earnings call transcripts
     3. Extract: revenue drivers, margin trends, management guidance, Q&A red flags
     4. Identify 3-5 company-specific KPIs (not generic — tailored to business model)
     5. Assess conviction level
     6. Write thesis with `save_research` tool
   - Include section-by-section extraction guidelines (what to pull from management commentary vs Q&A vs prepared remarks)

### Phase 4: Frontend — Research Tab (~1 day)

9. **New component: `frontend/src/components/ResearchTab.jsx`**
   - Fetches from `/api/files/research/by-symbol/{SYMBOL}`
   - If no research exists: show "No research yet" + "Ask agent to research" CTA
   - If research exists:
     - Conviction badge (color-coded)
     - Metrics grid (label, value, trend arrow) — reuse `MetricCard` pattern from Fundamentals
     - Tags as badges
     - Thesis body rendered as markdown (with `react-markdown` + `remark-gfm`)
     - "Last updated" timestamp
     - "Edit in Workspace" link → `/workspace` with the research file open

10. **Update `WatchlistsNew.jsx`**
    - Add `'research'` to tab list alongside chart/fundamentals/earnings/insiders
    - Add lazy-fetch logic for research tab (by symbol, not by endpoint slug)
    - Render `<ResearchTab>` in tab body

11. **Update `StockRow.jsx`** (WatchlistDetail page)
    - Same: add Research tab to the expanded view

### Phase 5: Tests (~0.5 day)

12. **`backend/tests/test_research_files.py`**
    - CRUD operations on research files
    - Frontmatter validation (missing symbol, bad conviction, malformed metrics)
    - by-symbol lookup
    - Raw text read/write

## Out of Scope (future)

- Auto-refresh research when new earnings drop (scheduler)
- Research diff/changelog (track thesis evolution over time)
- Research sharing / export to PDF
- Inline rich rendering of agent-generated research in chat (Epic #18 P2)
- Linking research to specific conversation threads

## Estimated Effort

~3 days total. Phases 1-2 are backend foundation, phase 3 is the agent skill, phase 4 is the UI, phase 5 is tests.
