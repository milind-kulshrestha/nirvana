# Calendar Dashboard — Plan

## Overview

A calendar dashboard for Nirvana that displays upcoming macro economic events and earnings calls. Built from scratch using free data sources — no paid APIs.

## Data Sources

### Macro Events — FRED API (Free)

- **Endpoint:** `GET https://api.stlouisfed.org/fred/releases/dates`
- **Key param:** `include_release_dates_with_no_data=true` — returns future scheduled release dates
- **Data:** CPI, GDP, Employment Situation, FOMC, PPI, Retail Sales, etc.
- **Auth:** Free API key (instant registration at fred.stlouisfed.org)
- **Rate limit:** 120 requests/min

### Earnings Calendar — Nasdaq Public API (Scrape)

- **Endpoint:** `GET https://api.nasdaq.com/api/calendar/earnings?date=YYYY-MM-DD`
- **Auth:** None (requires browser-like headers: User-Agent, Origin, Referer)
- **Data:** Ticker, company name, reporting time (BMO/AMC/TNS), EPS forecast, EPS actual, surprise %
- **Bonus endpoints:**
  - Dividends: `/api/calendar/dividends?date=YYYY-MM-DD`
  - IPOs: `/api/calendar/ipos?date=YYYY-MM-DD`
  - Splits: `/api/calendar/splits?date=YYYY-MM-DD`

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  Frontend (React + shadcn)                          │
│  ┌───────────────────────────────────────────────┐  │
│  │  CalendarDashboard                            │  │
│  │  - Month/week/day view toggle                 │  │
│  │  - Event type filters (macro, earnings, etc.) │  │
│  │  - Click-to-expand event details              │  │
│  └───────────────────────────────────────────────┘  │
└─────────────────────────┬───────────────────────────┘
                          │ GET /api/calendar/events
┌─────────────────────────┴───────────────────────────┐
│  Backend (FastAPI)                                   │
│  ┌───────────────────────────────────────────────┐  │
│  │  /api/calendar/events?from=...&to=...&type=.. │  │
│  │  /api/calendar/refresh (manual trigger)       │  │
│  └───────────────────────────────────────────────┘  │
│  ┌───────────────────────────────────────────────┐  │
│  │  CalendarService                              │  │
│  │  - fetch_fred_releases(from, to)              │  │
│  │  - fetch_nasdaq_earnings(date)                │  │
│  │  - refresh_calendar_cache()                   │  │
│  └───────────────────────────────────────────────┘  │
└─────────────────────────┬───────────────────────────┘
                          │
┌─────────────────────────┴───────────────────────────┐
│  SQLite — calendar_events table                      │
│  ┌───────────────────────────────────────────────┐  │
│  │  id | event_type | title | date | time        │  │
│  │  ticker | importance | meta_json              │  │
│  │  source | created_at | updated_at             │  │
│  └───────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────┘
```

## Database Schema

```sql
CREATE TABLE calendar_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,          -- 'macro', 'earnings', 'dividend', 'ipo', 'split'
    title TEXT NOT NULL,               -- e.g. "Consumer Price Index" or "AAPL Earnings"
    event_date DATE NOT NULL,
    event_time TEXT,                   -- 'BMO', 'AMC', 'TNS', or HH:MM
    ticker TEXT,                       -- NULL for macro events
    importance TEXT DEFAULT 'medium',  -- 'high', 'medium', 'low'
    source TEXT NOT NULL,              -- 'fred', 'nasdaq'
    meta_json TEXT,                    -- JSON blob for extra data (EPS estimates, etc.)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(event_type, title, event_date, ticker)
);

CREATE INDEX idx_calendar_date ON calendar_events(event_date);
CREATE INDEX idx_calendar_type ON calendar_events(event_type);
CREATE INDEX idx_calendar_ticker ON calendar_events(ticker);
```

## Implementation Phases

### Phase 1: Backend Scraper (1-2 days)

- [ ] Add `FRED_API_KEY` to config.py and .env.example
- [ ] Create `backend/app/lib/calendar_service.py`
  - FRED client: fetch upcoming release dates
  - Nasdaq scraper: fetch earnings by date range (loop over days)
  - Importance classification for FRED releases (CPI/FOMC/GDP = high)
- [ ] Create `calendar_events` table (alembic migration)
- [ ] Add refresh logic: daily cron or on-demand endpoint

### Phase 2: API Routes (0.5 day)

- [ ] `GET /api/calendar/events` — query by date range, event type, ticker
- [ ] `POST /api/calendar/refresh` — trigger manual refresh
- [ ] Return normalized JSON: `{ events: [...], meta: { last_refreshed } }`

### Phase 3: Frontend Calendar UI (2-3 days)

- [ ] Calendar component (month view with day cells)
- [ ] Event pills: color-coded by type (red=macro high, blue=earnings, green=dividend)
- [ ] Day detail panel: click a day to see full event list
- [ ] Filters: toggle event types, search by ticker
- [ ] Week view for denser information display

### Phase 4: Polish & Integration (1 day)

- [ ] Auto-refresh on app startup (background task)
- [ ] "Earnings this week" widget for main dashboard
- [ ] Agent integration: agent can query upcoming events for context
- [ ] Handle staleness: show "last updated" indicator

## Key Design Decisions

1. **Own scraper > library dependency** — `finance_calendars` is unmaintained; we write ~50 lines of httpx code instead
2. **SQLite cache** — scrape once daily, serve from local DB (fast, offline-capable)
3. **Importance scoring** — hardcoded list of high-importance FRED releases (CPI, NFP, FOMC, GDP, PPI, PCE)
4. **No paid APIs** — FRED is free; Nasdaq is public (just needs headers)

## Environment Variables

```
FRED_API_KEY=your-fred-api-key    # Free from https://fred.stlouisfed.org/docs/api/api_key.html
```

## Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| Nasdaq changes API format | Version the scraper, add response validation, alert on parse failure |
| Nasdaq blocks requests | Rotate User-Agent, add exponential backoff, respect rate limits |
| FRED API down | Cache aggressively (macro calendar rarely changes), retry with backoff |
| Missing earnings for small caps | Nasdaq covers all US-listed stocks; supplement with SEC EDGAR later if needed |

## Timeline

**Total estimate: 4-6 days**

- Phase 1: 1-2 days
- Phase 2: 0.5 day
- Phase 3: 2-3 days
- Phase 4: 1 day
