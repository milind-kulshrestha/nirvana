# Portfolio Tracking Page

**Date:** 2026-04-11  
**Status:** Design approved, ready for implementation

## Overview

A portfolio tracking page at `/portfolio` that ingests brokerage CSV exports (Fidelity format), stores positions, and overlays live prices between imports. Supports multiple accounts with aggregate and per-account views.

## Data Model

Single table: `portfolio_positions`. No `id` or `user_id` — desktop single-user app.

```python
class PortfolioPosition(Base):
    __tablename__ = "portfolio_positions"

    account_number   = Column(String, primary_key=True)
    symbol           = Column(String(20), primary_key=True)
    account_name     = Column(String)
    description      = Column(String)
    position_type    = Column(String)          # stock / ETF / cash / mutual fund
    quantity         = Column(Float)
    avg_cost_basis   = Column(Float)
    cost_basis_total = Column(Float)
    broker_price     = Column(Float)           # last price from CSV snapshot
    broker_price_change = Column(Float)        # last price change from CSV
    current_value    = Column(Float)           # broker's snapshot value
    today_gain_loss_dollar = Column(Float)
    today_gain_loss_pct    = Column(Float)
    total_gain_loss_dollar = Column(Float)
    total_gain_loss_pct    = Column(Float)
    percent_of_account     = Column(Float)
    imported_at      = Column(DateTime, default=datetime.utcnow)
```

**Composite PK:** `(account_number, symbol)` — unique per account, natural key for delete+replace on re-import.

**Import strategy:** extract account numbers present in the uploaded CSV → delete existing rows for those accounts → bulk insert new rows. Allows importing Fidelity and Schwab separately without clobbering each other.

## CSV Parsing

Fidelity CSV format has junk header/footer rows. Parser logic:

1. Scan lines until a line containing the expected column header is found
2. Read data rows from there
3. Skip rows where symbol is empty, `--`, starts with `Pending`, or is a subtotal row
4. Clean numeric strings: strip `$`, `,`, `%`, `+`; convert `(1234.56)` → `-1234.56`

Expected column header:
```
Account Number, Account Name, Symbol, Description, Quantity, Last Price,
Last Price Change, Current Value, Today's Gain/Loss Dollar,
Today's Gain/Loss Percent, Total Gain/Loss Dollar, Total Gain/Loss Percent,
Percent Of Account, Cost Basis Total, Average Cost Basis, Type
```

## Backend API

Route file: `backend/app/routes/portfolio.py`  
Prefix: `/api/portfolio`

### `POST /api/portfolio/import`
- Accepts `multipart/form-data` with `file` field (CSV)
- Parse CSV, extract account numbers
- Delete existing positions for those account numbers
- Bulk insert new rows
- Returns:
  ```json
  { "accounts": ["Brokerage IRA", "Joint"], "positions_count": 42, "imported_at": "..." }
  ```

### `GET /api/portfolio/positions`
- Returns all positions + derived accounts list
- Returns:
  ```json
  {
    "accounts": [{ "number": "...", "name": "..." }],
    "positions": [ ...all rows... ]
  }
  ```

### `DELETE /api/portfolio/positions`
- Deletes all positions (reset/testing)
- Returns `{ "deleted": N }`

## Frontend

### New files
```
frontend/src/pages/Portfolio.jsx
frontend/src/stores/portfolioStore.js
frontend/src/components/PortfolioRow.jsx
```

### Modified files
```
frontend/src/App.jsx                              ← add /portfolio route
frontend/src/components/layout/LeftSidebar.jsx   ← add nav item (Briefcase icon)
backend/app/main.py                               ← register portfolio router
backend/app/models/__init__.py                    ← export PortfolioPosition
```

### Zustand store (`portfolioStore.js`)
```js
{
  positions: [],       // raw from DB (broker snapshot)
  accounts: [],        // [{ number, name }]
  liveQuotes: {},      // { AAPL: { price, previousClose } }
  quotesLoading: bool,
  lastImport: null,    // imported_at timestamp
  activeAccount: 'all' // filter state
}
```

### Live price overlay

On page mount after positions load:

1. Extract tradeable symbols — skip rows where `position_type` contains "cash" or "money market", or symbol contains `**`, `--`, or is blank
2. Parallel fetch `/api/securities/{symbol}/quote` for each symbol
3. Derive live fields per position:
   - `livePrice = quote.price`
   - `liveValue = quantity * livePrice`
   - `liveTodayDollar = quantity * (livePrice - quote.previousClose)`
   - `liveTodayPct = (livePrice - quote.previousClose) / quote.previousClose * 100`
   - `liveTotalDollar = liveValue - costBasisTotal`
   - `liveTotalPct = liveTotalDollar / costBasisTotal * 100`
4. Summary cards sum live-computed values across filtered positions

## Page Layout (Option A)

### Summary bar
```
[Total Value $X]   [Day P&L +$X (+X%)]   [Total P&L +$X (+X%)]        [Import CSV]
```
All three stat cards color-coded green/red. Import button opens native file picker.

### Account tabs
```
[All]   [Brokerage IRA xxxxxxx]   [Joint xxxxxxx]   ...
```
- "All" aggregates across accounts; summary cards reflect filtered account
- Tab label = `account_name`; account number shown dimly truncated

### Positions table

Columns:
```
Symbol │ Description │ Type │ Qty │ Live Price ● │ Day $ │ Day % │ Total $ │ Total % │ Value │ % Acct │ Avg Cost
```

- Sortable by any column
- `Live Price ●` — green dot when live quote loaded, grey when showing broker snapshot
- Day $ / Day % / Total $ / Total % use `BarCell` (green/red background bar, same as ETFDashboard)
- Non-tradeable rows (cash, money market) shown muted, not expandable, no live dot
- Click any tradeable row to expand inline — one row expanded at a time

### Row expansion

Clicking a row expands it inline to show the full `StockRow` expanded panel:
- 6 tabs: **Chart**, **Fundamentals**, **Earnings**, **Analysts**, **Valuation**, **Insiders**
- Lazy-loaded per tab (same pattern as WatchlistDetail)
- Reuses `StockRow` component with `isExpanded=true` — no changes to StockRow needed
- `PortfolioRow` wraps: portfolio columns in collapsed state + `StockRow` expansion panel when open

## Agent Tools

After implementation, add to `builtin_tools.py`:
- `get_portfolio_positions` (READ) — returns positions, live values, account breakdown
- `get_portfolio_summary` (READ) — total value, day P&L, total P&L by account

## Implementation Order

1. DB model (`portfolio_positions`)
2. CSV parser utility
3. Backend routes (`/api/portfolio/*`)
4. Register router in `main.py`
5. `portfolioStore.js` — fetch + live price overlay logic
6. `PortfolioRow.jsx` — collapsed row + StockRow expansion
7. `Portfolio.jsx` — summary cards + account tabs + table
8. Wire into `App.jsx` + `LeftSidebar.jsx`
9. Agent tools (`get_portfolio_positions`, `get_portfolio_summary`)
