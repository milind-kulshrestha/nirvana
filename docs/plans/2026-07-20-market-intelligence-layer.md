# Market Intelligence Layer

**Status:** DRAFT — awaiting feature-list approval (Part 1). Do not build until approved.
**Date:** 2026-07-20
**Inspired by:** [koala73/worldmonitor](https://github.com/koala73/worldmonitor) (studied locally; AGPL-3.0 — design ideas only, **no source copied**).
**Relates to:** epic #86 (Proactive Loop), #98 (Daily Briefing), epic #76 (Alerts), paused #80 (Tauri notifications) / #81 (alerts dashboard).

---

## Why this exists

Nirvana already ships a news→signals→briefing pipeline (#98): `feeds.py` fetches
RSS, `NewsItem`/`Signal`/`BriefingRun` back a SENSE→SCORE→WRITE→CHECK→LOG loop, and
one headless agent turn writes the `daily-briefing` view. worldmonitor is a
geopolitical dashboard — different domain — but its finance subsystem has six
**disciplines** our version lacks. This plan ports those disciplines into
Nirvana's existing machinery (agent tools + briefing + alerts + a later page),
adapted to investment research. It is **not** a rebuild: every feature extends a
seam that already exists.

### Gap analysis (what we're actually adding)

| worldmonitor discipline | Nirvana today (`path`) | The gap we close |
|---|---|---|
| Deterministic **market-internals / regime composite** feeding the LLM | Briefing is news-only; all scoring is LLM-assigned. No index/commodity/rate awareness | **A** — a computed regime score + internals, fed to the briefing and the agent |
| **Feed registry** with categories + **source tiering** | 5 flat feeds; `lookback_hours` defined but **never applied** (`feeds.py:55` unused) | **B** — categorized/tiered registry + freshness discipline (fixes a latent bug) |
| **False-freshness guard** (no date ⇒ never "fresh") | `published_at=None` stored, no gate | **B** — `published_missing` flag + lookback filter |
| **Headline↔symbol matching** | News staged unlinked to holdings | **C** — deterministic matcher + link table |
| **Signal convergence** (N signals cluster on one subject) | `Signal` rows are flat | **D** — read-side clustering + score |
| **Breaking-news gating** (recency/cooldown/dedup/tier/importance) | Alerts are price-threshold; briefing is once/day | **E** — a `news_breaking` evaluator + gating, wired to #80/#81 |

---

# PART 1 — FEATURE LIST (for approval)

Six features, one epic, shipped in three phases. Each is one issue / one branch /
one PR. **Phase 1–2 need no new UI** — everything flows through agent tools and
the existing daily-briefing view. Phase 3 adds alerts + a dedicated page.

| # | Feature | In plain terms | Phase |
|---|---------|----------------|-------|
| **A** | **Market internals & regime composite** | Track the market's "weather": VIX, yield curve, credit spreads, breadth, index trend → one 0–100 *risk-on/risk-off* score with a component breakdown. The briefing and the agent both get it, so a briefing can open with "risk-off day: curve inverted, VIX elevated" instead of guessing. Covers your **index + commodity tracking** ask. | 1 |
| **B** | **Feed registry + source tiering + freshness** | Grow the 5 flat feeds into a categorized registry (markets / macro / commodities / rates / crypto), tag each source with a quality **tier**, and actually enforce the "only recent news" window that's currently defined-but-ignored. Undated items never masquerade as fresh. Covers your **newsfeed** ask. | 1 |
| **C** | **News ↔ your holdings** | Automatically link each headline to the watchlist/portfolio symbols it mentions (ticker + company-name matching), so "3 headlines touch your holdings today" is a fact, not an LLM guess. | 2 |
| **D** | **Signal convergence** | When several independent signals stack on the same name over a couple of weeks ("earnings beat + guidance raise + sector upgrade all on NVDA"), surface that convergence with a score. Builds on the signals the briefing already records. | 2 |
| **E** | **Intraday breaking-news alerts** | Fire a real-time alert when genuinely important news breaks on a symbol you care about — with the noise controls that make it usable (dedupe, cooldowns, recency, source-tier gating). Reuses the existing alert engine; wires into the paused desktop-notification (#80) and dashboard (#81) work. | 3 |
| **F** | **Market Radar page** | A dedicated dashboard: the regime gauge, commodity/index tiles, and a live "news on your holdings" feed — a standing surface for continuous monitoring, once the data layer (A/C/D) is proven. | 3 |

**Explicitly out of scope** (worldmonitor has them; not investment-research): the
3D globe / map layers, flight/AIS/military tracking, the Country Instability
Index, the 281-proto contract layer. Prediction markets already exist in Nirvana
(`routes/prediction_markets.py`) — not re-adding.

**Approve / adjust the six above and the phasing, then I build Phase 1 under `/flow` (TDD, one issue per feature).**

---

# PART 2 — ARCHITECTURE (for implementation)

## 0. Contracts this must honor (non-negotiable)

- **Dual-mode.** New tables auto-create under SQLite; add an Alembic migration for
  cloud (`settings.is_sqlite` gates any SQLite-only logic). [arch-contracts #1]
- **Envelopes wrap once.** The regime module *consumes* `market_data.*` envelopes
  (`{"data","meta"}`); it checks `meta.error` before reading `data` and **never**
  imports `wrap_market_result`. [arch-contracts #3, `market_data.py:9`]
- **Config resolution.** Feed registry + composite weights resolve env →
  `~/.nirvana/...json` → default. No hardcoded keys. [arch-contracts #2]
- **Permissions + StateLog.** New agent tools are **READ** (auto-allow). The only
  mutation/external action is E firing a notification — it rides the alert
  service seam that already logs. No new destructive tool. [arch-contracts #4]
- **Schema-first.** Each feature defines ONE canonical schema (below), consumed
  *whole* by agent tool + briefing + page alike. [feedback: schema-first]
- **TDD.** Failing test first, per feature. Backend: pytest + SQLite. Frontend
  (F): vitest + happy-dom. Theme tokens + `format.js` for F. [non-negotiables]

## 1. Canonical schemas (define first, consume everywhere)

**A — regime composite** (returned by tool + `/api/radar`, embedded in briefing context):
```jsonc
{
  "as_of": "2026-07-20T13:30:00Z",
  "regime": "risk-off",              // risk-on | neutral | risk-off
  "score": 38,                        // 0..100  (100 = max risk-on)
  "components": [
    {"key":"vix","label":"Volatility (VIX)","value":18.4,"contribution":+8,"stale":false},
    {"key":"curve_10y","label":"10Y yield","value":4.21,"contribution":-4,"stale":false},
    {"key":"trend_spx","label":"S&P vs 200DMA","value":0.03,"contribution":+6,"stale":false},
    {"key":"breadth","label":"% of watchlist >200DMA","value":0.52,"contribution":+4,"stale":false}
  ],
  "meta": {"provider":"computed","fetched_at":"...","inputs_stale":["hy_spread"]}
}
```

**B — feed registry entry** (`~/.nirvana/briefing/feeds.json`) + `NewsItem` additions:
```jsonc
// feeds.json entry (backward-compatible: tier/type default when absent)
{"name":"Reuters Business","url":"...","category":"markets","tier":1,"type":"wire"}
// NewsItem gains: source_tier:int (default 3), published_missing:bool (default false)
```

**C — news↔symbol link** (new table `news_symbol_links`):
```
news_item_id (fk) · symbol · match_kind (ticker|name) · matched_text
```

**D — convergence cluster** (computed read-side over `signals`; no new table):
```jsonc
{"subject":"NVDA","subject_type":"symbol","window_days":14,
 "signal_count":4,"distinct_types":3,"convergence_score":74,
 "signal_types":["earnings","guidance","macro"],
 "signals":[{"signal_id":..,"run_date":"..","signal_type":"..","score":..,"why_now":".."}]}
```

**E — gated breaking candidate + evaluator params:**
```jsonc
// monitor loop builds snapshot["breaking"] (single best, post-gating) per symbol
{"headline":"..","source":"..","tier":1,"importance":62,"link":"..","published_at":".."}
// Alert.params for condition_type "news_breaking"
{"min_importance":40,"sensitivity":"critical-and-high"}
```

## 2. Per-feature build plan

### A — Market internals & regime composite  → Phase 1

**Data source (lazy path first).** Reuse existing `market_data.get_quote` /
`get_history` / `get_ohlcv` with a **curated symbol set** — no new provider op for
the MVP:
- VIX `^VIX`, 10Y `^TNX`, 30Y `^TYX`, 13wk `^IRX`; S&P `^GSPC`, Nasdaq `^IXIC`.
- Commodities: gold `GC=F`, WTI `CL=F`, nat gas `NG=F`, copper `HG=F`; dollar `DX-Y.NYB`; BTC `BTC-USD`.
- **Validate these resolve on yfinance before coding the composite** (one throwaway
  script). `ponytail:` if a symbol 404s, drop it from the set — don't add a provider.
- **2s10s** true 2Y and **HY OAS** are *not* on Yahoo. MVP composite uses
  10Y-level + trend + VIX + breadth (Yahoo-only). A true 2s10s + HY-spread needs a
  **FRED provider** (`DGS2`, `BAMLH0A0HYM2`) — split as a **follow-up child (A2)**,
  not blocking. `ponytail: Yahoo-only composite, add FRED when the curve/credit
  inputs matter.`

**Optional provider children (all free public APIs — verified against
worldmonitor's `docs/data-sources.mdx`).** Each is a new **op-keyed provider**
per contract #6 — a provider method + `OPS`/`DEFAULT_CHAINS` entry in
`registry.py` + one orchestrator fn in `market_data.py` with a TTL constant
(the single wrap point). The composite module consumes their envelopes; it never
wraps. Ship A1 (Yahoo-only) first; add these when the input proves worth the dep:

| Child | Provider | New op | Adds to composite | TTL |
|---|---|---|---|---|
| **A2** | **FRED** (St. Louis Fed) | `macro_series(series_id)` — `DGS2`,`DGS10`,`BAMLH0A0HYM2` | true 2s10s curve + HY credit spread | 6–24 h |
| **A3** | **EIA** (US Energy Info Admin) | `energy_inventory(product)` — crude/gas stocks | commodity-fundamentals leg (inventory Δ vs price) | 24 h |
| **A4** | **CoinGecko** | `crypto_market()` — total mcap, BTC dominance | crypto risk-appetite leg (breadth beyond Yahoo's `BTC-USD` price) | 15–60 min |

`ponytail:` A3/A4 are additive risk-appetite/commodity legs, not gates — the
composite stays valid with any leg stale (schema A already carries `stale` +
`inputs_stale`). Each is independently shippable and independently skippable.

**New module** `app/lib/market_internals.py` (consumes envelopes, wraps nothing):
- `INTERNALS_SYMBOLS` + `COMPONENT_WEIGHTS` via config resolution (env →
  `~/.nirvana/market_internals.json` → default) so weights are tunable without a
  deploy. `ponytail: starter weights are a guess — the knob is the point, tune on
  real data.`
- `compute_regime() -> dict` (schema A): fetch each symbol's quote/history, derive
  each component's contribution, sum → 0..100, map to label. Missing/stale input ⇒
  `stale:true` + excluded from the sum (never fabricate a component). Cache the
  result in the existing DuckDB market cache under a short TTL (~15 min) so the
  page (F) and briefing share one computation.

**Agent tool** `get_market_internals` (READ, auto-allow) in `builtin_tools.py` via
`build_builtin_registry()` — same shape as `handle_get_news_items`
(`builtin_tools.py:1108`). Add block-type mapping if it should render as a card.

**Briefing integration** — extend the contract, don't replace scoring:
- `daily-briefing.md` SENSE step: add "call `get_market_internals`; state the
  regime in the WRITE narrative." Additive — the LLM keeps per-signal scoring
  (non-negotiable #1: no capability lost).
- `runner.py:31` `RUN_ALLOW` += `"get_market_internals"`.
- History: write one `__regime__` `Signal` per run (`subject_type="theme"`) so the
  regime is queryable over time with zero new tables.

**TDD:** `compute_regime` with stubbed envelopes → known score; stale input
excluded from sum; all-stale ⇒ `regime:"neutral"` + `inputs_stale` populated;
tool returns schema-A shape.

### B — Feed registry + tiering + freshness  → Phase 1

**`feeds.py` changes:**
- Extend `DEFAULT_FEEDS_CONFIG` with more categories (markets/macro/commodities/
  rates/crypto) + `tier`/`type` per feed. Ported source URLs adapt worldmonitor's
  finance feed list (Google-News-RSS proxies + native RSS) — **reference only**,
  re-typed for Nirvana's config shape.
- **Fix the latent bug:** `lookback_hours` (`feeds.py:55`) is defined but never
  applied. Apply it in `fetch_all_feeds`/`stage_news_items`: an item older than the
  window is not staged as fresh.
- **False-freshness guard:** carry `published_missing` on `FeedItem`; a missing/
  unparseable `pubDate` ⇒ `published_missing=True` ⇒ excluded from the lookback
  window (ported discipline from `feed-date.ts:effectivePubDateMs`). Still staged
  (visible in catalog), just never "recent."
- `source_tier_for(feed) -> int` helper (config-driven), used by E's gating.

**Model:** `NewsItem` += `source_tier` (default 3), `published_missing` (default
false). SQLite auto-creates; **Alembic migration for cloud**.

**TDD:** undated item ⇒ `published_missing`, excluded from lookback but staged;
item older than `lookback_hours` excluded; tier defaults to 3 when unset; existing
dedupe-on-`guid_hash` still green.

### C — News ↔ holdings  → Phase 2

**Matcher** `app/lib/briefing/news_match.py` — port `matchesMarketHeadline`
(`daily-market-brief.ts:229`): word-boundary regex for short tickers (≤4 chars),
substring for company names; strip common tokens (`inc`, `corp`, `ltd`…).
- Input: staged `NewsItem`s + the user's watchlist/portfolio symbols (+ names
  resolved via `market_data`/securities).
- Output: `news_symbol_links` rows (schema C).

**Table** `news_symbol_links` (new model + migration). Join table over JSON column
so "news for symbol X" is an indexable query. `ponytail: join table not a JSON
blob — the query pattern is symbol→news, which a blob can't index.`

**Tool/integration:** extend `handle_get_news_items` (`builtin_tools.py:1108`) with
an optional `symbol`/`holdings_only` filter; briefing SENSE gets pre-linked news so
"touches your holdings" is deterministic.

**TDD:** `AAPL`/`Apple` match; `CAT` does not match "category"; multi-symbol
headline → multiple links; link filter returns only linked items.

### D — Signal convergence  → Phase 2

**Pure read-side** over `signals` — **no new table** (`ponytail: signals already
carry subject/type/score/run_date — cluster on read`). `app/lib/briefing/
convergence.py`:
- `convergence(db, user_id, window_days=14) -> list[cluster]` (schema D).
- Score (ported/adapted from `signal-aggregator.ts:548`):
  `min(100, distinct_types*20 + min(30, count*6) + recency_bonus + avg_score/5)`.
  `ponytail: weights are a first cut; tune once real signal history exists.`

**Tool** `get_signal_convergence` (READ). Briefing HISTORY step (contract) can note
convergence for shortlisted subjects.

**TDD:** 3 types on one subject > 1 type on another; single signal ⇒ low; window
excludes old runs; empty history ⇒ `[]`.

### E — Intraday breaking-news alerts  → Phase 3

**Fits the existing evaluator seam** (`alerts/registry.py`, `alerts/evaluators.py`).
Read `alerts/evaluation.py` (the monitor loop) before starting.
- **Gating** `app/lib/alerts/news_gating.py` — port `breaking-news-alerts.ts`:
  recency window, per-event cooldown, global cooldown, dedupe (hash of
  title+source+host), importance threshold, **tier gating** (tier ≥3 keyword-only
  ⇒ suppress), best-of-batch. State (dedupe/cooldown) persists via
  `Alert.last_triggered_at` + a small dedupe helper keyed in-DB (reuse `NewsItem`;
  no browser localStorage).
- **`NewsBreakingEvaluator`** (`condition_type="news_breaking"`): the loop's data
  fetch builds `snapshot["breaking"]` (single gated candidate per symbol via B's
  feeds + C's links); `evaluate(params, snapshot)` checks presence + `min_importance`
  + sensitivity. Register in `build_alert_registry()` (`registry.py:95`).
- **Firing/notify** reuses the alert service path entirely — wires to #80 (Tauri
  notification) / #81 (dashboard). No new destructive tool.

**TDD:** duplicate within cooldown suppressed; tier-3 keyword-only suppressed;
below `min_importance` no-trip; one alert per batch; `repeat` re-arms.

**As built (#185):** knobs live in `news_gating.DEFAULTS` (recency 60 min on
`published_at`, undated + tier >= 3 dropped, global cooldown 15 min per user,
per-alert cooldown = `REPEAT_COOLDOWN`). Dedupe keys on `NewsItem.guid_hash`,
kept in `Alert.params["_fired"]` (cap 200, no migration). Importance 0-100 comes
from OpenRouter Jev (`typesafe/jev-1.13`, Decisions API Score question, levels
minor/notable/major/critical -> 0/33/67/100, key `OPENROUTER_API_KEY` ->
`openrouter_api_key`); no key / error / timeout / confidence < 0.5 falls back to
tier base (T1 40, T2 25) + 15 per keyword hit, cap 100. Feeds are fetched inside
the alert eval job only when a `news_breaking` alert is armed; the trip event
carries the candidate under `event["breaking"]`. `stage_news_items` now converts
`published_at` to UTC before dropping the offset.

### F — Market Radar page  → Phase 3

**Backend** `GET /api/radar/snapshot` (mount in `main.py`) aggregating A (regime) +
C (news-on-holdings) + D (convergence). Consumes envelopes; checks `meta.error`.

**Frontend** `src/pages/MarketRadar.jsx` + route in `App.jsx` + LeftSidebar entry.
Regime gauge, commodity/index tiles (`get_quote` per curated symbol), holdings-news
feed. **Theme tokens only** (`bg-card`, `text-foreground`, amber `primary`); numbers
through `format.js`; SVG gauge resolves colors from CSS vars at render.

**TDD (vitest):** renders regime + components from a fixture; stale component shows
a staleness marker; empty states for no-news / no-convergence.

## 3. Build order & epic breakdown

New epic **"Market Intelligence Layer"** (refs #86, #76), children:

| Child | Feature | Phase | Depends on | New table / migration? |
|---|---|---|---|---|
| A1 | Regime composite (Yahoo-only) + tool + briefing | 1 | — | no (reuses Signal) |
| A2 | FRED provider → true 2s10s + HY spread | 1* | A1 | no (new provider) |
| A3 | EIA provider → oil/gas inventory leg | 1* | A1 | no (new provider) |
| A4 | CoinGecko provider → crypto risk-appetite leg | 1* | A1 | no (new provider) |
| B | Feed registry + tiering + freshness (+lookback fix) | 1 | — | yes (NewsItem cols) |
| C | News↔holdings matcher + link table | 2 | B | yes (`news_symbol_links`) |
| D | Signal convergence + tool | 2 | — | no |
| E | Breaking-news gating + evaluator | 3 | B, C | no (reuses Alert) |
| F | Market Radar page + `/api/radar` | 3 | A, C, D | no |

\*A2/A3/A4 are optional, independent provider children — ship A1 (Yahoo-only)
first; add each when its input (curve/credit, commodity inventory, crypto breadth)
proves worth the dependency. All free public APIs.

**Recommended first PR:** **B** (self-contained, fixes a real bug, unblocks C+E),
then **A1** (highest value, no schema change). File the epic + A1/B via `/flow`
grill before building.

## 4. Open questions / calibration knobs

1. **Composite weights & regime thresholds** (A) — starter values are guesses;
   they're config-resolved knobs, tune on real data. Which components matter most
   to you?
2. **Provider children** (A2/A3/A4) — FRED (rates/credit), EIA (energy inventory),
   CoinGecko (crypto breadth) are all in-plan as optional legs. A1 ships Yahoo-only
   first; which leg do you want next? (ECB + BIS are free siblings if euro-area /
   global rates ever matter.)
3. **Alert delivery** (E) — desktop toast only (#80), or also the dashboard (#81)?
4. **Radar vs briefing overlap** (F) — page as a live mirror of the briefing view,
   or a distinct real-time surface?
