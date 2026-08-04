# Handoff: Nirvana UI Consistency & Motion Cleanup

## Overview
This package implements the findings of a design audit of the Nirvana frontend (`milind-kulshrestha/nirvana`, `frontend/`). It removes friction, improves readability, unifies the experience across views, and eliminates jarring motion. It is structured as **one Epic with 6 stories (P0–P5)**; the 30 audit findings map to stories as acceptance criteria.

Audited surfaces: Agent Hub, Watchlists, Portfolio, Alerts, Calendar, Views (plus the app shell they share).

## About the Design Files
`Frontend Design Review.dc.html` (+ `support.js`) is a **design reference created in HTML** — an annotated audit document with pixel-faithful recreations of the current screens, numbered friction pins, and a fix per finding. It is **not production code**. The task is to apply the fixes described below **inside the existing codebase** (React 19 + Vite + Tailwind 3 + shadcn/ui, wrapped in Tauri 2), using its established patterns (`cva` variants, Radix primitives, semantic Tailwind tokens from `src/index.css`).

## Fidelity
The recreations in the audit are **high-fidelity representations of the CURRENT app** (the "before"). The fixes are specified as precise token/behavior changes, not redesigned mockups — implement them by modifying the existing components listed per story.

---

## The Epic

**Epic: UI consistency & motion cleanup**
Order matters: P0–P2 are small, token-level PRs that de-risk everything after them. P3–P5 touch behavior and layout.

---

### Story P0 — Kill the black→white launch flash (NEW, not in the audit doc)
The first jarring moment in the app: the Tauri window opens dark/black, then snaps to `#fafafa` when the webview paints. A shorter version of the same flash can appear on hard route reloads.

**Changes**
1. `frontend/src-tauri/tauri.conf.json` — set the window `backgroundColor` to `#fafafa` so the native window is never black:
   ```json
   "windows": [{ "backgroundColor": "#fafafa", ... }]
   ```
   (Tauri 2: `app.windows[].backgroundColor`; also set `"visible": false` + show the window on the frontend's first paint via `getCurrentWindow().show()` for a zero-flash launch.)
2. `frontend/index.html` — inline a critical style in `<head>` so the background exists before the JS bundle loads:
   ```html
   <style>html,body,#root{background:#fafafa;margin:0;height:100%}</style>
   ```
3. Startup screen: keep its existing 300ms fade-out, but give it the same `#fafafa` background (it must never be a different color from the app behind it).
4. If/when dark mode ships: mirror with `prefers-color-scheme` in both the inline style and the Tauri config (`#0a0a0a`).

**Acceptance criteria**
- Cold launch shows no black frame at any point (record screen at 60fps to verify).
- Route reloads and the startup→app transition are background-stable.

---

### Story P1 — One selected-state token
*Kills findings 1, 3, 8, 16, 23, 26.*

Today there are **five** "active/selected" treatments:
- GlobalTopNav: `bg-primary/15 text-primary border border-primary/40`, `rounded-xl` (12px)
- LeftSidebar threads: `bg-primary/10 text-primary`, `rounded-md` (6px)
- Watchlists list tabs: solid `bg-primary text-primary-foreground`, `rounded-full`
- Calendar: segmented `bg-primary/10 text-primary` + filter pills `bg-primary/10 border-primary/30 rounded-full`
- ViewsLayout tabs: `bg-primary/15 text-primary border border-primary/40 rounded-lg`

**Change**: one canonical selected state — `bg-primary/10 text-primary`, **no border**, radius from the component's own shape (pill stays pill, tab stays 8px). Implement as a `cva` variant or a `selected` class in `index.css` and apply in: `GlobalTopNav.jsx`, `LeftSidebar.jsx`, `WatchlistsNew.jsx` (list tabs), `CalendarDashboard.jsx` (view toggle + filter pills), `ViewsLayout.jsx` (`tabClasses`).

**Acceptance criteria**: a screenshot pass across all six surfaces shows visually identical selected treatment (tint + accent text); zero `border-primary/30|40` on selection states.

---

### Story P2 — Accent token + one number formatter
*Kills findings 0, 14, 15, 18.*

**Accent (finding 0)**: `src/index.css` still ships Apple Blue while the design system mandates Bloomberg Amber (swapped 2026-04-20). Change:
```css
--primary: 38 92% 50%;           /* #f59e0b */
--primary-foreground: 26 80% 8%; /* dark ink — white text vibrates on amber */
--ring: 38 92% 50%;
--chart-1: 38 92% 50%;
```
Grep for hardcoded `#0071e3` / `0b84ff` remnants and replace with the token. Dark mode: keep amber (`38 92% 55%` if contrast needs a lift).

**Formatting (findings 14, 15, 18)**: add `src/lib/format.js` with `fmtCurrency`, `fmtPct`, `fmtDelta`:
- Currency: cents max; whole dollars above $100k (`$482,916` not `$482,916.4271`)
- Deltas: always signed, always with ▲/▼ arrow glyph (not color-only), `font-mono tabular-nums`
- Cards: dollars first, percent second, same slot on every card; remove the gradient from Portfolio's "Total value" card (all four cards flat)
Use in `Portfolio.jsx`, `PortfolioRow.jsx`, `StockRow.jsx`, summary cards.

**Acceptance criteria**: no raw `toFixed`/`toLocaleString` money formatting left in pages; all deltas carry an arrow; every screen renders amber.

---

### Story P3 — Motion policy: nothing moves unless the user moved it
*Kills findings 5, 11, 13, 19, 21, 24, 27.*

1. **Agent canvas auto-scroll (5)** — `CanvasStream.jsx`: replace unconditional `scrollIntoView({behavior:'smooth'})` per streamed block with: track `isPinnedToBottom` (scrollTop within 40px of max); only follow the stream when pinned; show a "↓ Jump to latest" affordance otherwise. Never use `scrollIntoView`.
2. **Watchlists expand reflow (11)** — animate row-detail height 180ms `cubic-bezier(0.4,0,0.2,1)`; never collapse+expand two rows in the same frame.
3. **Refresh spinner swap (13)** — `WatchlistsNew.jsx`: keep stale rows rendered during polls; update cells in place; 250ms background tint on changed cells. The table never unmounts.
4. **Route snap (19)** — shared page container (same max-width + padding, see P4) + 120ms opacity fade on route mount.
5. **Alerts create/edit form (21)** — `AlertsDashboard.jsx`: move CreateForm into the existing Dialog component (as Watchlists' Create Watchlist), or animate its height 180ms.
6. **Calendar day panel (24)** — `CalendarDashboard.jsx`: DayDetail becomes an absolute overlay (200ms slide) so the grid never re-measures; cross-fade Month↔Week (row heights 112↔256px must not hard-jump).
7. **Views tab switch (27)** — `ViewPage.jsx`: don't `setView(undefined)` on slug change; keep previous view mounted at 60% opacity while fetching, swap when ready.

Timings come from the existing system: 150/250/350ms, `cubic-bezier(0.4, 0, 0.2, 1)`. No bounces, no springs.

**Acceptance criteria**: with content mid-read, no user-visible element moves during: agent streaming, 10s watchlist polls, alert creation, calendar day-click, views tab switch.

---

### Story P4 — One header, one page container
*Kills findings 1, 2, 4, 20.*

1. Merge `GlobalTopNav` (56px) + per-page `TopBar` (48px) into **one 56px bar**: section nav left (grouped **Research · Market · System**, long tail behind an overflow menu — nothing scrolls horizontally), page-contextual controls right.
2. Agent-only sidebar: chat history/Library sidebar renders only on Agent routes.
3. `PageHeader` component (title 22px `tracking-tight`, optional subtitle 12px muted, actions slot) used by Watchlists, Portfolio, Alerts, Calendar; Alerts drops its bespoke icon+18px header. Status chips revert to tint-only (no border).
4. Shared page container: `max-w-7xl mx-auto px-6` everywhere (canvas keeps its 800px reading column inside it).
5. Agent top bar: keep conversation + Canvas/Chat toggle inline; token meter + Memory move into a `•••` menu; Memory hidden entirely while unavailable (no 40%-opacity dead control).

**Acceptance criteria**: exactly one header bar on every route; identical page gutters; nav never overflows at 1280px width.

---

### Story P5 — Progressive table density
*Kills findings 6, 7, 9, 10, 12, 22, 25, 28.*

1. **Watchlists (9, 10, 12)**: default to 7 columns (Symbol, Price, Chg%, YTD%, P/E, Mkt Cap, 52W); rest behind a per-list "Columns" popover (persisted). Color **text only** — background bars become opt-in for one user-chosen focus column. Header labels 11px min. 52W marker: neutral gray dot, hover target = whole cell.
2. **Agent blocks (6)**: keep the role badge; drop the timeline rail, tinted border, and backdrop blur.
3. **Compose bar (7)**: helper text 12px; one stable placeholder; shortcut hints on focus only.
4. **Alerts delete (22)**: shared destructive-confirm dialog (replaces both the native `confirm()` on Watchlists and the silent delete on Alerts) — or optimistic delete + 5s Undo toast. One pattern, used everywhere.
5. **Calendar pills (25)**: 12px floor; 1-letter type prefix (E/D/S/▸) so event type survives without color.
6. **Views editing (28)**: inline rename + block reorder on the view page; "Edit JSON" demoted to an overflow menu item.

**Acceptance criteria**: no interactive text below 12px anywhere; destructive actions always confirm or offer undo; Watchlists default view fits 1280px without horizontal scroll.

---

## Design Tokens (target values)
From the bound Nirvana design system (`colors_and_type.css`):

| Token | Value |
|---|---|
| Background | `hsl(0 0% 98%)` `#fafafa` |
| Foreground | `hsl(0 0% 8.6%)` `#161616` |
| Primary (accent) | `hsl(38 92% 50%)` `#f59e0b` — dark ink `#1a1205` on top |
| Success | `hsl(142 71% 45%)` `#34c759` |
| Destructive | `hsl(4 100% 59%)` `#ff3b30` |
| Warning | `hsl(32 100% 50%)` `#ff9500` |
| Border | `hsl(0 0% 91%)` `#e8e8e8` (inputs `#d9d9d9`) |
| Muted surface / text | `#f5f5f5` / `#7a7a7a` |
| Radius | 8px base (sm 4 / md 6 / lg 8); pills `rounded-full` |
| Motion | 150 / 250 / 350ms, `cubic-bezier(0.4, 0, 0.2, 1)` |
| Type | Apple system stack; mono = IBM Plex Mono; body 14px; micro-label 10px ALL-CAPS `tracking-widest` |
| Chips | Always `bg-<color>/10 text-<color>` — tint + text, **no border**, no solid fills except the primary button |

## State Management
No new global state. Local additions: `isPinnedToBottom` (canvas), persisted column config per watchlist (`localStorage` or existing settings store), previous-view retention in `ViewPage` (keep last loaded view while `slug` changes).

## Assets
None required. Icons remain Lucide (stroke 1.75, 2.25 when selected). No emoji, no new imagery.

## Files in this bundle
- `README.md` — this document (self-sufficient; implement from here)
- `Frontend Design Review.dc.html` + `support.js` — the annotated audit: open in a browser to see every finding pinned on a recreation of the current UI, with per-finding fixes. Finding numbers referenced above (0–29) match the pins in this file.

## Source files touched (by story)
- P0: `src-tauri/tauri.conf.json`, `index.html`, startup screen component
- P1: `index.css`, `GlobalTopNav.jsx`, `LeftSidebar.jsx`, `WatchlistsNew.jsx`, `CalendarDashboard.jsx`, `ViewsLayout.jsx`
- P2: `index.css`, new `lib/format.js`, `Portfolio.jsx`, `PortfolioRow.jsx`, `StockRow.jsx`
- P3: `CanvasStream.jsx`, `WatchlistsNew.jsx`, `AlertsDashboard.jsx`, `CalendarDashboard.jsx`, `ViewPage.jsx`, `App.jsx` (route fade)
- P4: `AppShell.jsx`, `GlobalTopNav.jsx`, `TopBar.jsx`, new `PageHeader.jsx`, all pages
- P5: `WatchlistsNew.jsx`, `CanvasBlock.jsx`, `ComposeBar.jsx`, `AlertsDashboard.jsx`, `CalendarDashboard.jsx`, `ViewPage.jsx`
