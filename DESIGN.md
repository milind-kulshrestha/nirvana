# Nirvana — Design System (`Obsidian Terminal`)

> **Design North Star:** Linear's razor-sharp craft + Fey's tactile financial allure + Bloomberg's instant signal density.
> Dark-first obsidian surfaces, hairline borders, refined Amber Gold as Nirvana's signature brand accent, crisp Emerald/Coral market telemetry, and keyboard-first workflows that make analyzing markets feel effortless and magnetic.

---

## 1. Philosophy & Visual Identity

Old financial apps look like gray spreadsheets wrapped in thick borders. Nirvana is an **Obsidian Terminal** — a calm, high-contrast instrument where the chrome disappears into layered dark obsidian so live prices, sparklines, momentum heat, and AI intelligence glow with clarity.

### Core Principles
1. **Layered Obsidian Depth (No Flat Gray Boxes):** Hierarchy comes from subtle luminance steps (`#07090D` canvas → `#0C1017` panel → `#121822` elevated card → `#18202E` hover/active) separated by crisp 1px hairlines (`rgba(255,255,255,0.06)`–`0.10`) and subtle top-edge specular highlights — never heavy drop shadows or thick gray borders.
2. **Signal Over Chrome:** 90% of the canvas is quiet obsidian/slate (or porcelain in Light mode). Only three hues carry visual energy:
   - **Amber Gold** (`#F59E0B` / `#FBBF24`) — Nirvana's brand voice, active focus, AI intelligence, primary CTAs.
   - **Electric Emerald** (`#10B981` / `#34D399`) — Positive returns, bullish momentum, above MA200.
   - **Crisp Coral** (`#F43F5E` / `#FB7185`) — Drawdowns, bearish momentum, destructive alerts.
3. **Tabular Precision Everywhere:** Every price, percentage, ratio, share count, and timestamp uses `JetBrains Mono` (or system monospace fallback) with `font-variant-numeric: tabular-nums` so columns lock to the pixel and live updates never jitter.
4. **Glued-to-the-Screen Interactivity:**
   - Instant selection: clicking or arrow-keying (`↑` / `↓`) through a ticker immediately updates the sticky live Inspector without page reloads or modal friction.
   - Inline micro-telemetry: gradient area sparklines with live terminal dot, MA200 range gauges, heat-scaled multi-period return tiles (`1D`–`1Y`), and market breadth bars.
   - Frictionless keyboard flow: `/` focuses search, `↑`/`↓` steps through tickers, `A` opens quick-add ticker, `Esc` clears focus.
5. **Dark-First, Dual-Mode Native:** Dark mode (`Obsidian`) is the default experience. Light mode (`Porcelain`) mirrors every elevation step with crisp alabaster `#F7F8FA` canvas, pure white elevated cards, and tuned high-contrast ink so both modes feel intentional and refined.

---

## 2. Color System & Semantic Tokens

All colors live as HSL CSS custom properties in [`frontend/src/index.css`](frontend/src/index.css). Components must use semantic Tailwind tokens (`bg-background`, `bg-card`, `text-success`, `border-border`) — never hardcoded hexes.

### Dark Mode — Obsidian (Default)
| Token | HSL | Approx Hex | Role |
|---|---|---|---|
| `--background` | `222 30% 4.5%` | `#080A0F` | Deep obsidian canvas (launch background) |
| `--surface-1` | `222 26% 7.5%` | `#0E121A` | Sidebar, top nav, recessed panes |
| `--card` | `222 24% 9.5%` | `#121722` | Primary cards, inspector panels |
| `--popover` | `222 24% 11%` | `#151B28` | Floating menus, dialogs, tooltips |
| `--secondary` | `222 20% 14%` | `#1C2230` | Segmented tracks, chips, secondary controls |
| `--muted` | `222 18% 13%` | `#1B202C` | Recessed pills, table zebra/skeletons |
| `--accent` | `222 20% 16%` | `#202736` | Row hover, subtle interactive lift |
| `--foreground` | `210 25% 96%` | `#F2F5F9` | Primary ink (never pure harsh `#fff`) |
| `--muted-foreground` | `215 16% 58%` | `#8492A6` | Labels, metadata, axis text |
| `--border` | `220 18% 16%` | `#212734` | Hairline structural dividers |
| `--input` | `220 18% 20%` | `#2A3242` | Interactive control borders |
| `--primary` | `38 92% 55%` | `#F7A928` | Refined Amber Gold — brand, AI, focus |
| `--primary-foreground` | `26 85% 8%` | `#261503` | High-contrast dark espresso ink on Amber |
| `--success` | `158 72% 48%` | `#22D395` | Electric Emerald — gains, bullish |
| `--destructive` | `351 89% 62%` | `#F44E6A` | Crisp Coral — losses, bearish, danger |
| `--warning` | `32 95% 56%` | `#FB9B24` | Warm Amber-Orange — caution, below MA200 |

### Light Mode — Porcelain (Opt-in Toggle)
| Token | HSL | Approx Hex | Role |
|---|---|---|---|
| `--background` | `220 20% 97.5%` | `#F7F8FA` | Crisp cool-alabaster canvas |
| `--surface-1` | `220 18% 95%` | `#EEF0F4` | Sidebar & recessed containers |
| `--card` | `0 0% 100%` | `#FFFFFF` | Pure crisp elevated surfaces |
| `--foreground` | `222 32% 10%` | `#111622` | Deep ink |
| `--muted-foreground` | `218 13% 44%` | `#626C7F` | Secondary labels |
| `--border` | `220 16% 89%` | `#DFE3EA` | Crisp subtle dividers |
| `--primary` | `38 92% 50%` | `#F59E0B` | Signature Amber Gold |
| `--success` | `158 76% 36%` | `#16A36D` | Deep readable Emerald |
| `--destructive` | `351 82% 52%` | `#E11D48` | Crisp readable Rose-Coral |

### Elevation & Luminous Treatments
- **Glass Chrome (`.glass-bar`):** `bg-surface-1/80 backdrop-blur-xl border-b border-border/80`.
- **Specular Card Edge (`.surface-card`):** `bg-card border border-border/80 shadow-[inset_0_1px_0_0_hsl(var(--specular)/0.06)]`.
- **Active Selection Glow:** `bg-primary/[0.10] text-primary ring-1 ring-inset ring-primary/25` (replaces flat tint-only selection where emphasis matters).
- **Momentum Edge Indicator:** 2px vertical accent bar on the left edge of ticker rows — Emerald for positive, Coral for negative, Amber when selected.
- **Heat-Scaled Return Pills:** Multi-period return tiles (`1D`–`1Y`) subtly scale opacity/saturation with magnitude (`<1%` calm, `1%–5%` medium, `>5%` vivid) so hot movers jump off the screen effortlessly.

---

## 3. Typography System

Loaded via Google Fonts in `frontend/index.html` with crisp local fallbacks:
- **UI & Display Sans:** `'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif`
- **Financial Data & Mono:** `'JetBrains Mono', 'SF Mono', ui-monospace, monospace`

### Scale & Rules
| Role | Size / Leading | Weight | Tracking | Font |
|---|---|---|---|---|
| Page Title | `22px / 28px` | `700` | `-0.025em` | Sans |
| Inspector Ticker Hero | `26px / 30px` | `700` | `-0.02em` | Mono |
| Inspector Price Hero | `28px / 32px` | `700` | `-0.03em` | Mono `tabular-nums` |
| Section Heading | `13px / 18px` | `600` | `-0.01em` | Sans |
| Eyebrow / Telemetry Label | `10px / 14px` | `600` | `+0.08em` uppercase | Sans |
| Ticker Row Symbol | `13px / 18px` | `700` | `-0.01em` | Mono |
| Row Price / Metric | `13px / 18px` | `600` | `0` | Mono `tabular-nums` |
| Body / Description | `13px / 20px` | `400` | `0` | Sans |
| Micro Badge / Pill | `11px / 14px` | `600` | `0` | Mono `tabular-nums` |

---

## 4. Layout & Shell Architecture

### Global Top Navigation (`GlobalTopNav.jsx`)
- Sleek `48px` (`h-12`) translucent glass top bar (`.glass-bar`).
- Removes noisy decorative text (no `"NAVIGATION"` label).
- Compact pill nav items with subtle active Amber bottom-indicator / glass pill and crisp icons.
- Right-side **Quick Controls**: Live **Theme Toggle** (instant Dark/Light flip from anywhere!) + **Command Palette** (`⌘K`) pill hint so power features are always visible and one click away.

### Page Canvas
- Full-bleed workspace utilization (`h-full`) for cockpit pages (Watchlists, Agent Hub, Radar) rather than narrow boxed containers floating in whitespace.
- Crisp hairline pane dividers (`border-border/70`) separating list/navigation panes from live detail inspectors.

---

## 5. Watchlists Command Deck Blueprint (Pilot Implementation)

The Watchlists page (`/watchlists`) establishes Nirvana's flagship **Split-Pane Command Deck** pattern:

1. **Market Pulse Strip (Top Telemetry Bar):**
   - **Breadth & Momentum Summary:** Total tracked tickers, equal-weighted Avg Day Move (with emerald/coral glow badge), Gainers vs. Losers visual breadth bar, and `% Above MA200` trend health bar.
   - **Top Mover & Laggard Spotlights:** Clickable ticker pills (`▲ NVDA +4.82%`, `▼ INTC -2.14%`) that immediately jump the Inspector to that stock.
2. **Watchlist Switcher & Command Toolbar:**
   - Horizontal pill strip: **`All Tickers`** aggregate tab + one pill per Watchlist showing name, ticker count, and live avg day `%` badge. Active watchlist pill reveals subtle rename/delete actions.
   - Toolbar controls: Live instant filter input (`/` shortcut), Sort selector (`Day Move`, `Ticker A–Z`, `Price`, `Above MA200`), Mode switcher (**Deck** split-pane vs. **Boards** bento overview), Refresh button (with live spinning icon), and **`+ New Watchlist`** Amber CTA.
3. **Deck Mode — Split-Pane Workspace (`~44%` Ticker Tape / `~56%` Live Inspector):**
   - **Left Pane (Interactive Ticker Tape):**
     - Inline quick-add ticker bar (`+ Add ticker to [Watchlist]…` + Enter) — zero modal friction for adding stocks!
     - Sticky column header (`Ticker`, `Trend`, `Price`, `Day %`).
     - High-craft stock rows: 2px momentum left bar, bold mono ticker + truncated company name + subtle green/amber MA200 dot, smooth cubic-bezier SVG gradient sparkline with terminal price dot, crisp right-aligned tabular price + signed dollar change, vibrant emerald/coral `%` pill.
     - Full keyboard navigation: `↑` / `↓` glides selection across rows and live-streams the Inspector on the right.
   - **Right Pane (Sticky Live Stock Inspector):**
     - **Hero Header:** Big ticker + company name + watchlist badge + MA200 status badge, massive tabular price + signed dollar & percent change, **`Ask AI`** button (serialized live stock context), and Remove action.
     - **MA200 Position Gauge + Multi-Period Return Tape:** Visual horizontal gauge showing distance above/below the 200-day moving average, paired with a 6-tile heat-scaled return strip (`1D`, `1W`, `1M`, `3M`, `YTD`, `1Y`).
     - **Segmented Deep-Dive Deck:** Sleek segmented bar (`Chart`, `Fundamentals`, `Earnings`, `Insiders`, `Research`) hosting an obsidian-tuned TradingView Lightweight Chart (`Candles` / `Line` / `Area` + volume histogram) and lazy-loaded analytical panels.
4. **Boards Mode — Bento Overview:**
   - For scanning all watchlists simultaneously: sleek 2–3 column obsidian bento cards with live breadth micro-bars, top mover callout, gradient sparkline rows, and one-click jump into the Deck Inspector for any stock.

---

## 6. Motion & Micro-Interaction Guidelines

- **Snappy, Never Floaty:** `120ms–180ms` `cubic-bezier(0.2, 0, 0, 1)` for hovers, selection shifts, and tab switches.
- **Tactile Feedback:** Buttons use `active:scale-[0.98]`; live refresh icons spin smoothly; newly loaded inspector panes fade in softly (`150ms`).
- **Zero Layout Shift:** All live numeric values use `tabular-nums`; in-place quote refresh never unmounts or blanks existing rows.

---

## 7. App-Wide Rollout Status

All core Nirvana surfaces now implement the `Obsidian Terminal` system:
1. **Shell & Navigation:** `GlobalTopNav.jsx`, `LeftSidebar.jsx`, `TopBar.jsx`, `AgentDrawer.jsx`, `CommandPalette.jsx`, `PageHeader.jsx`.
2. **Watchlists (`Watchlists.jsx`):** Split-pane Command Deck (Market Pulse strip, Ticker Tape with sparklines, sticky `StockInspector`) + Boards bento view.
3. **Portfolio (`Portfolio.jsx` & `PositionInspector.jsx`):** KPI telemetry strip, clickable semantic allocation ribbon, and Deck (split-pane Holdings Tape + sticky `PositionInspector`) / Table dual-mode view with keyboard navigation.
4. **Market Radar (`MarketRadar.jsx`):** Luminous gradient regime semicircle gauge with arc terminal orb, live macro pulse tiles with 30-day sparklines, 11-sector SPDR heatmap with breadth bar, converging signals, and holdings news.
5. **Agent Hub (`AgentHub.jsx` & `components/canvas/`):** Obsidian prose/artifact cards, inline figure provenance badges, amber intelligence accents, floating composer dock.
6. **Calendar, Alerts, Research, Views, Workflows, Logs, Settings:** Unified `PageHeader`, `surface-card` elevation, status/symbol filtering, and semantic tokens across all surfaces.
