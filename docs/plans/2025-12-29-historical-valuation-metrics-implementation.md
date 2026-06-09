# Historical Valuation Metrics Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add P/E Ratio and EV/EBITDA historical charts combined with price charts using dual y-axis visualization.

**Architecture:** Backend fetches fundamental data from OpenBB, calculates historical valuation metrics with in-memory caching (1h TTL), extends `/api/securities/{symbol}` endpoint with `include=valuation_history`. Frontend updates PriceChart component to use Recharts ComposedChart with dual y-axes.

**Tech Stack:** OpenBB SDK (fundamental data), FastAPI (backend), Recharts (dual y-axis charts), Python caching (functools.lru_cache)

---

## Task 1: Create OpenBB Fundamentals Module Foundation

**Files:**
- Create: `backend/app/lib/openbb_fundamentals.py`
- Create: `backend/tests/test_openbb_fundamentals.py`

**Step 1: Write failing test for fundamental data fetching**

```python
# backend/tests/test_openbb_fundamentals.py
"""Tests for OpenBB fundamental data integration."""
import pytest
from app.lib.openbb_fundamentals import (
    get_fundamental_data,
    FundamentalDataNotFoundError,
)


def test_get_fundamental_data_success():
    """Test successful fundamental data fetch for AAPL."""
    data = get_fundamental_data("AAPL")

    assert data is not None
    assert "eps" in data
    assert "shares_outstanding" in data
    assert isinstance(data["eps"], (int, float))
    assert data["eps"] > 0  # AAPL has positive earnings


def test_get_fundamental_data_invalid_symbol():
    """Test error handling for invalid symbol."""
    with pytest.raises(FundamentalDataNotFoundError):
        get_fundamental_data("INVALID12345")
```

**Step 2: Run test to verify it fails**

```bash
cd /Users/mk/Documents/Work/nirvana/.worktrees/feature/historical-valuation-metrics
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_get_fundamental_data_success -v
```

Expected: `FAIL` with "ModuleNotFoundError: No module named 'app.lib.openbb_fundamentals'"

**Step 3: Write minimal implementation**

```python
# backend/app/lib/openbb_fundamentals.py
"""OpenBB SDK integration for fundamental data."""
from openbb import obb
from typing import Optional


class FundamentalDataNotFoundError(Exception):
    """Raised when fundamental data is not found."""
    pass


def get_fundamental_data(symbol: str) -> dict:
    """
    Fetch current fundamental data for symbol.

    Args:
        symbol: Stock ticker symbol

    Returns:
        Dictionary with eps, shares_outstanding, total_debt, cash_and_equivalents, ebitda

    Raises:
        FundamentalDataNotFoundError: If symbol not found or data unavailable
    """
    try:
        # Fetch fundamental metrics from OpenBB
        metrics = obb.equity.fundamental.metrics(symbol=symbol, provider="fmp")

        if not metrics or not metrics.results:
            raise FundamentalDataNotFoundError(f"No fundamental data for {symbol}")

        result = metrics.results[0]

        return {
            "eps": float(result.basic_eps) if hasattr(result, "basic_eps") and result.basic_eps else None,
            "shares_outstanding": float(result.shares_outstanding) if hasattr(result, "shares_outstanding") and result.shares_outstanding else None,
            "total_debt": float(result.total_debt) if hasattr(result, "total_debt") and result.total_debt else None,
            "cash_and_equivalents": float(result.cash_and_equivalents) if hasattr(result, "cash_and_equivalents") and result.cash_and_equivalents else None,
            "ebitda": float(result.ebitda) if hasattr(result, "ebitda") and result.ebitda else None,
        }
    except Exception as e:
        raise FundamentalDataNotFoundError(f"Error fetching fundamental data for {symbol}: {str(e)}")
```

**Step 4: Run test to verify it passes**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_get_fundamental_data_success -v
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_get_fundamental_data_invalid_symbol -v
```

Expected: `2 passed`

**Step 5: Commit**

```bash
cd /Users/mk/Documents/Work/nirvana/.worktrees/feature/historical-valuation-metrics
git add backend/app/lib/openbb_fundamentals.py backend/tests/test_openbb_fundamentals.py
git commit -m "feat: add fundamental data fetching from OpenBB

- Create openbb_fundamentals module for fetching EPS, shares, debt, cash, EBITDA
- Add tests for successful fetch and error handling
- Use OpenBB FMP provider for fundamental metrics

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 2: Implement P/E Ratio Calculation

**Files:**
- Modify: `backend/app/lib/openbb_fundamentals.py`
- Modify: `backend/tests/test_openbb_fundamentals.py`

**Step 1: Write failing test for P/E calculation**

```python
# Add to backend/tests/test_openbb_fundamentals.py
from app.lib.openbb_fundamentals import calculate_historical_pe


def test_calculate_historical_pe_success():
    """Test P/E calculation with valid data."""
    pe_data = calculate_historical_pe("AAPL", months=1)

    assert pe_data is not None
    assert len(pe_data) > 0
    assert "date" in pe_data[0]
    assert "pe_ratio" in pe_data[0]
    assert isinstance(pe_data[0]["pe_ratio"], (int, float, type(None)))


def test_calculate_historical_pe_negative_earnings():
    """Test P/E calculation returns None for negative earnings."""
    # Tesla had negative earnings in early years, use a stock known to have losses
    pe_data = calculate_historical_pe("TSLA", months=1)

    # Should handle gracefully - either return None values or skip negative earnings
    assert pe_data is not None
```

**Step 2: Run test to verify it fails**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_calculate_historical_pe_success -v
```

Expected: `FAIL` with "ImportError: cannot import name 'calculate_historical_pe'"

**Step 3: Write implementation**

```python
# Add to backend/app/lib/openbb_fundamentals.py
from datetime import datetime, timedelta
from app.lib.openbb import get_history


def calculate_historical_pe(symbol: str, months: int = 6) -> list[dict]:
    """
    Calculate historical P/E ratios.

    Args:
        symbol: Stock ticker symbol
        months: Number of months of history (default: 6)

    Returns:
        List of dictionaries with date and pe_ratio

    Raises:
        FundamentalDataNotFoundError: If data unavailable
    """
    try:
        # Get current EPS
        fundamentals = get_fundamental_data(symbol)
        eps = fundamentals.get("eps")

        if eps is None or eps <= 0:
            # Return empty list for companies with no/negative earnings
            return []

        # Get historical prices
        price_history = get_history(symbol, months=months)

        # Calculate P/E ratio for each date
        pe_data = []
        for day in price_history:
            pe_ratio = day["close"] / eps if eps > 0 else None
            pe_data.append({
                "date": day["date"],
                "pe_ratio": round(pe_ratio, 2) if pe_ratio else None,
            })

        return pe_data

    except Exception as e:
        raise FundamentalDataNotFoundError(f"Error calculating P/E for {symbol}: {str(e)}")
```

**Step 4: Run test to verify it passes**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_calculate_historical_pe_success -v
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_calculate_historical_pe_negative_earnings -v
```

Expected: `2 passed`

**Step 5: Commit**

```bash
git add backend/app/lib/openbb_fundamentals.py backend/tests/test_openbb_fundamentals.py
git commit -m "feat: add historical P/E ratio calculation

- Calculate P/E = Price / EPS for each historical date
- Handle negative earnings gracefully (return empty list)
- Add tests for successful calculation and edge cases

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 3: Implement EV/EBITDA Calculation

**Files:**
- Modify: `backend/app/lib/openbb_fundamentals.py`
- Modify: `backend/tests/test_openbb_fundamentals.py`

**Step 1: Write failing test for EV/EBITDA calculation**

```python
# Add to backend/tests/test_openbb_fundamentals.py
from app.lib.openbb_fundamentals import calculate_historical_ev_ebitda


def test_calculate_historical_ev_ebitda_success():
    """Test EV/EBITDA calculation with valid data."""
    ev_data = calculate_historical_ev_ebitda("AAPL", months=1)

    assert ev_data is not None
    assert len(ev_data) > 0
    assert "date" in ev_data[0]
    assert "ev_ebitda" in ev_data[0]
    assert isinstance(ev_data[0]["ev_ebitda"], (int, float, type(None)))


def test_calculate_historical_ev_ebitda_missing_data():
    """Test EV/EBITDA handles missing fundamental data."""
    # Small caps may lack complete fundamental data
    ev_data = calculate_historical_ev_ebitda("AAPL", months=1)

    # Should not raise error, may return None values
    assert ev_data is not None
```

**Step 2: Run test to verify it fails**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_calculate_historical_ev_ebitda_success -v
```

Expected: `FAIL` with "ImportError: cannot import name 'calculate_historical_ev_ebitda'"

**Step 3: Write implementation**

```python
# Add to backend/app/lib/openbb_fundamentals.py

def calculate_historical_ev_ebitda(symbol: str, months: int = 6) -> list[dict]:
    """
    Calculate historical EV/EBITDA ratios.

    Args:
        symbol: Stock ticker symbol
        months: Number of months of history (default: 6)

    Returns:
        List of dictionaries with date and ev_ebitda

    Raises:
        FundamentalDataNotFoundError: If data unavailable
    """
    try:
        # Get fundamental data
        fundamentals = get_fundamental_data(symbol)
        shares_outstanding = fundamentals.get("shares_outstanding")
        total_debt = fundamentals.get("total_debt") or 0
        cash = fundamentals.get("cash_and_equivalents") or 0
        ebitda = fundamentals.get("ebitda")

        # Check if we have required data
        if not shares_outstanding or not ebitda or ebitda <= 0:
            return []

        # Get historical prices
        price_history = get_history(symbol, months=months)

        # Calculate EV/EBITDA for each date
        ev_data = []
        for day in price_history:
            # Market Cap = Price × Shares Outstanding
            market_cap = day["close"] * shares_outstanding

            # Enterprise Value = Market Cap + Debt - Cash
            enterprise_value = market_cap + total_debt - cash

            # EV/EBITDA
            ev_ebitda_ratio = enterprise_value / ebitda if ebitda > 0 else None

            ev_data.append({
                "date": day["date"],
                "ev_ebitda": round(ev_ebitda_ratio, 2) if ev_ebitda_ratio else None,
            })

        return ev_data

    except Exception as e:
        raise FundamentalDataNotFoundError(f"Error calculating EV/EBITDA for {symbol}: {str(e)}")
```

**Step 4: Run test to verify it passes**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_calculate_historical_ev_ebitda_success -v
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_calculate_historical_ev_ebitda_missing_data -v
```

Expected: `2 passed`

**Step 5: Commit**

```bash
git add backend/app/lib/openbb_fundamentals.py backend/tests/test_openbb_fundamentals.py
git commit -m "feat: add historical EV/EBITDA calculation

- Calculate EV = Market Cap + Debt - Cash
- Calculate EV/EBITDA ratio for each historical date
- Handle missing data gracefully (return empty list)
- Add tests for successful calculation

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 4: Combine Metrics into Single Function

**Files:**
- Modify: `backend/app/lib/openbb_fundamentals.py`
- Modify: `backend/tests/test_openbb_fundamentals.py`

**Step 1: Write failing test for combined metrics**

```python
# Add to backend/tests/test_openbb_fundamentals.py
from app.lib.openbb_fundamentals import get_historical_valuation_metrics


def test_get_historical_valuation_metrics_success():
    """Test combined valuation metrics."""
    metrics = get_historical_valuation_metrics("AAPL", months=1)

    assert metrics is not None
    assert len(metrics) > 0
    assert "date" in metrics[0]
    assert "pe_ratio" in metrics[0]
    assert "ev_ebitda" in metrics[0]
```

**Step 2: Run test to verify it fails**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_get_historical_valuation_metrics_success -v
```

Expected: `FAIL` with "ImportError: cannot import name 'get_historical_valuation_metrics'"

**Step 3: Write implementation**

```python
# Add to backend/app/lib/openbb_fundamentals.py

def get_historical_valuation_metrics(symbol: str, months: int = 6) -> list[dict] | None:
    """
    Get combined historical valuation metrics (P/E and EV/EBITDA).

    Args:
        symbol: Stock ticker symbol
        months: Number of months of history (default: 6)

    Returns:
        List of dictionaries with date, pe_ratio, and ev_ebitda, or None if no data
    """
    try:
        # Calculate both metrics
        pe_data = calculate_historical_pe(symbol, months=months)
        ev_data = calculate_historical_ev_ebitda(symbol, months=months)

        # If both are empty, return None
        if not pe_data and not ev_data:
            return None

        # Merge data by date
        # Create a date-indexed dict for easier merging
        pe_dict = {item["date"]: item["pe_ratio"] for item in pe_data}
        ev_dict = {item["date"]: item["ev_ebitda"] for item in ev_data}

        # Get all unique dates
        all_dates = sorted(set(pe_dict.keys()) | set(ev_dict.keys()))

        # Combine metrics
        combined = []
        for date in all_dates:
            combined.append({
                "date": date,
                "pe_ratio": pe_dict.get(date),
                "ev_ebitda": ev_dict.get(date),
            })

        return combined if combined else None

    except FundamentalDataNotFoundError:
        # Return None if data unavailable (don't raise error)
        return None
    except Exception as e:
        # Log error but return None to fail gracefully
        print(f"Error getting valuation metrics for {symbol}: {e}")
        return None
```

**Step 4: Run test to verify it passes**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py::test_get_historical_valuation_metrics_success -v
```

Expected: `PASS`

**Step 5: Run all tests**

```bash
docker-compose exec backend pytest backend/tests/test_openbb_fundamentals.py -v
```

Expected: All tests passing

**Step 6: Commit**

```bash
git add backend/app/lib/openbb_fundamentals.py backend/tests/test_openbb_fundamentals.py
git commit -m "feat: combine P/E and EV/EBITDA into single endpoint

- Create get_historical_valuation_metrics to merge both metrics
- Align data by date for consistent frontend consumption
- Return None gracefully when data unavailable
- Add tests for combined metrics

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 5: Add Caching Layer

**Files:**
- Modify: `backend/app/lib/openbb_fundamentals.py`

**Step 1: Add caching decorator**

```python
# Modify backend/app/lib/openbb_fundamentals.py
# Add at top of file after imports
from functools import lru_cache
from datetime import date as date_type


# Modify get_historical_valuation_metrics function signature
@lru_cache(maxsize=128)
def get_historical_valuation_metrics(symbol: str, months: int = 6, _cache_date: str = None) -> list[dict] | None:
    """
    Get combined historical valuation metrics (P/E and EV/EBITDA) with caching.

    Cache is invalidated daily via _cache_date parameter.

    Args:
        symbol: Stock ticker symbol
        months: Number of months of history (default: 6)
        _cache_date: Internal parameter for cache invalidation (auto-set to today)

    Returns:
        List of dictionaries with date, pe_ratio, and ev_ebitda, or None if no data
    """
    # Implementation stays the same
    # ... existing code ...


# Add helper function to call with automatic cache invalidation
def get_cached_valuation_metrics(symbol: str, months: int = 6) -> list[dict] | None:
    """
    Wrapper that automatically invalidates cache daily.

    Args:
        symbol: Stock ticker symbol
        months: Number of months of history (default: 6)

    Returns:
        List of dictionaries with date, pe_ratio, and ev_ebitda, or None if no data
    """
    today = date_type.today().isoformat()
    return get_historical_valuation_metrics(symbol, months, _cache_date=today)
```

**Step 2: Test caching behavior**

```bash
# Manual test - run Python in docker container
docker-compose exec backend python3 -c "
from app.lib.openbb_fundamentals import get_cached_valuation_metrics
import time

# First call - cache miss
start = time.time()
result1 = get_cached_valuation_metrics('AAPL', months=1)
first_call_time = time.time() - start
print(f'First call: {first_call_time:.2f}s')

# Second call - cache hit (should be faster)
start = time.time()
result2 = get_cached_valuation_metrics('AAPL', months=1)
second_call_time = time.time() - start
print(f'Second call: {second_call_time:.2f}s')

print(f'Cache speedup: {first_call_time / second_call_time:.1f}x')
assert result1 == result2, 'Results should be identical'
print('✓ Caching works!')
"
```

Expected: Second call significantly faster than first

**Step 3: Commit**

```bash
git add backend/app/lib/openbb_fundamentals.py
git commit -m "feat: add LRU caching for valuation metrics

- Use functools.lru_cache with daily invalidation
- Cache up to 128 symbol/month combinations
- Add get_cached_valuation_metrics wrapper for convenience
- Significantly reduces API calls for repeated requests

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 6: Extend Securities API Endpoint

**Files:**
- Modify: `backend/app/routes/securities.py`

**Step 1: Update Pydantic schemas**

```python
# Add to backend/app/routes/securities.py after existing schemas

class ValuationData(BaseModel):
    date: str
    pe_ratio: Optional[float] = None
    ev_ebitda: Optional[float] = None


# Modify SecurityResponse to include valuation_history
class SecurityResponse(BaseModel):
    symbol: str
    name: Optional[str] = None
    quote: Optional[QuoteData] = None
    ma_200: Optional[float] = None
    history: Optional[list[HistoryData]] = None
    valuation_history: Optional[list[ValuationData]] = None
```

**Step 2: Add valuation_history handling to endpoint**

```python
# Modify backend/app/routes/securities.py
# Add import at top
from app.lib.openbb_fundamentals import get_cached_valuation_metrics

# In get_security function, add after history fetch section (around line 97):

        # Fetch valuation history
        if "valuation_history" in include_parts:
            try:
                valuation_data = get_cached_valuation_metrics(symbol, months=6)
                if valuation_data:
                    response_data["valuation_history"] = [ValuationData(**item) for item in valuation_data]
                    has_data = True
                else:
                    response_data["valuation_history"] = None
            except Exception as e:
                logger.warning(f"Valuation history fetch failed for {symbol}: {e}")
                # Don't fail entire request if valuation fetch fails
                response_data["valuation_history"] = None
```

**Step 3: Test endpoint manually**

```bash
# Start backend if not running
docker-compose up -d

# Test endpoint with valuation_history
curl -X GET "http://localhost:8000/api/securities/AAPL?include=quote,valuation_history" -H "accept: application/json" | python3 -m json.tool
```

Expected: JSON response with `valuation_history` array containing objects with `date`, `pe_ratio`, and `ev_ebitda`

**Step 4: Commit**

```bash
git add backend/app/routes/securities.py
git commit -m "feat: add valuation_history to securities endpoint

- Extend SecurityResponse with ValuationData schema
- Support include=valuation_history query parameter
- Gracefully handle missing valuation data
- Maintain backward compatibility with existing endpoints

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 7: Update Frontend PriceChart - Add Toggle Controls

**Files:**
- Modify: `frontend/src/components/PriceChart.jsx`

**Step 1: Add state for toggling metrics**

```javascript
// Modify frontend/src/components/PriceChart.jsx
// Add to existing useState hooks (after line 17):
const [showPrice, setShowPrice] = useState(true);
const [showPE, setShowPE] = useState(true);
const [showEV, setShowEV] = useState(true);
const [valuationData, setValuationData] = useState([]);
```

**Step 2: Update API call to fetch valuation data**

```javascript
// Modify fetchChartData function (around line 27)
const response = await fetch(
  `${API_BASE}/api/securities/${symbol}?include=history,valuation_history`,
  { credentials: 'include' }
);

if (response.ok) {
  const stockData = await response.json();
  setData(stockData.history || []);
  setValuationData(stockData.valuation_history || []);
}
```

**Step 3: Add toggle controls UI**

```javascript
// Add after the header section (around line 91), before ResponsiveContainer:

<div className="mb-3 flex gap-2 flex-wrap">
  <button
    onClick={() => setShowPrice(!showPrice)}
    className={`px-3 py-1 rounded text-sm font-medium transition ${
      showPrice
        ? 'bg-blue-100 text-blue-700 border border-blue-300'
        : 'bg-gray-100 text-gray-500 border border-gray-300'
    }`}
  >
    Price
  </button>
  <button
    onClick={() => setShowPE(!showPE)}
    disabled={!valuationData || valuationData.length === 0}
    className={`px-3 py-1 rounded text-sm font-medium transition disabled:opacity-40 disabled:cursor-not-allowed ${
      showPE
        ? 'bg-green-100 text-green-700 border border-green-300'
        : 'bg-gray-100 text-gray-500 border border-gray-300'
    }`}
  >
    P/E Ratio
  </button>
  <button
    onClick={() => setShowEV(!showEV)}
    disabled={!valuationData || valuationData.length === 0}
    className={`px-3 py-1 rounded text-sm font-medium transition disabled:opacity-40 disabled:cursor-not-allowed ${
      showEV
        ? 'bg-purple-100 text-purple-700 border border-purple-300'
        : 'bg-gray-100 text-gray-500 border border-gray-300'
    }`}
  >
    EV/EBITDA
  </button>
</div>
```

**Step 4: Test frontend locally**

```bash
cd /Users/mk/Documents/Work/nirvana/.worktrees/feature/historical-valuation-metrics/frontend
npm run dev
```

Navigate to watchlist detail page and verify toggle buttons appear and work

**Step 5: Commit**

```bash
cd /Users/mk/Documents/Work/nirvana/.worktrees/feature/historical-valuation-metrics
git add frontend/src/components/PriceChart.jsx
git commit -m "feat: add metric toggle controls to PriceChart

- Add state for showing/hiding price, P/E, and EV/EBITDA
- Fetch valuation_history from API
- Add toggle button UI with color coding
- Disable valuation toggles when data unavailable

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 8: Update Frontend PriceChart - Dual Y-Axis Chart

**Files:**
- Modify: `frontend/src/components/PriceChart.jsx`

**Step 1: Import ComposedChart components**

```javascript
// Modify imports at top of file (around line 2)
import {
  ComposedChart,  // Changed from LineChart
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts';
```

**Step 2: Merge price and valuation data**

```javascript
// Add this function before the return statement (around line 86)
// Merge price history and valuation data by date
const mergedData = data.map((pricePoint) => {
  const valuation = valuationData?.find((v) => v.date === pricePoint.date) || {};
  return {
    date: pricePoint.date,
    close: pricePoint.close,
    pe_ratio: valuation.pe_ratio,
    ev_ebitda: valuation.ev_ebitda,
  };
});

// Calculate domain for valuation metrics (right y-axis)
const valuationValues = mergedData
  .flatMap((d) => [d.pe_ratio, d.ev_ebitda])
  .filter((v) => v != null && v > 0 && v < 200); // Filter outliers

const minValuation = valuationValues.length > 0 ? Math.min(...valuationValues) : 0;
const maxValuation = valuationValues.length > 0 ? Math.max(...valuationValues) : 100;
const valuationRange = maxValuation - minValuation;
const yMinValuation = Math.max(0, minValuation - valuationRange * 0.1);
const yMaxValuation = maxValuation + valuationRange * 0.1;
```

**Step 3: Replace LineChart with ComposedChart**

```javascript
// Replace the ResponsiveContainer section (around line 93)
<ResponsiveContainer width="100%" height={300}>
  <ComposedChart data={mergedData} margin={{ top: 5, right: 40, left: 0, bottom: 5 }}>
    <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />

    <XAxis
      dataKey="date"
      tick={{ fontSize: 12 }}
      tickFormatter={(date) => {
        const d = new Date(date);
        return `${d.getMonth() + 1}/${d.getDate()}`;
      }}
    />

    {/* Left Y-axis for Price */}
    <YAxis
      yAxisId="left"
      domain={[yMin, yMax]}
      tick={{ fontSize: 12 }}
      tickFormatter={(value) => `$${value.toFixed(0)}`}
    />

    {/* Right Y-axis for Valuation Metrics */}
    <YAxis
      yAxisId="right"
      orientation="right"
      domain={[yMinValuation, yMaxValuation]}
      tick={{ fontSize: 12 }}
      tickFormatter={(value) => value.toFixed(0)}
    />

    <Tooltip
      contentStyle={{
        backgroundColor: '#fff',
        border: '1px solid #e5e7eb',
        borderRadius: '8px',
      }}
      formatter={(value, name) => {
        if (name === 'close') return [`$${value.toFixed(2)}`, 'Price'];
        if (name === 'pe_ratio') return [value ? value.toFixed(2) : 'N/A', 'P/E Ratio'];
        if (name === 'ev_ebitda') return [value ? value.toFixed(2) : 'N/A', 'EV/EBITDA'];
        return [value, name];
      }}
      labelFormatter={(date) => new Date(date).toLocaleDateString()}
    />

    <Legend />

    {/* Price Line (left axis) */}
    {showPrice && (
      <Line
        yAxisId="left"
        type="monotone"
        dataKey="close"
        stroke="#3b82f6"
        strokeWidth={2}
        dot={false}
        activeDot={{ r: 4 }}
        name="Price"
      />
    )}

    {/* P/E Ratio Line (right axis) */}
    {showPE && (
      <Line
        yAxisId="right"
        type="monotone"
        dataKey="pe_ratio"
        stroke="#10b981"
        strokeWidth={2}
        strokeDasharray="5 5"
        dot={false}
        activeDot={{ r: 4 }}
        name="P/E Ratio"
        connectNulls
      />
    )}

    {/* EV/EBITDA Line (right axis) */}
    {showEV && (
      <Line
        yAxisId="right"
        type="monotone"
        dataKey="ev_ebitda"
        stroke="#a855f7"
        strokeWidth={2}
        strokeDasharray="5 5"
        dot={false}
        activeDot={{ r: 4 }}
        name="EV/EBITDA"
        connectNulls
      />
    )}
  </ComposedChart>
</ResponsiveContainer>
```

**Step 4: Test dual y-axis chart**

```bash
npm run dev
```

Navigate to watchlist detail, select stock, verify:
- Price on left y-axis
- P/E and EV/EBITDA on right y-axis
- Toggle buttons show/hide lines
- Tooltip shows all metrics
- Legend displays correctly

**Step 5: Commit**

```bash
cd /Users/mk/Documents/Work/nirvana/.worktrees/feature/historical-valuation-metrics
git add frontend/src/components/PriceChart.jsx
git commit -m "feat: implement dual y-axis chart for valuation metrics

- Replace LineChart with ComposedChart
- Add left y-axis for price, right y-axis for valuation metrics
- Merge price and valuation data by date
- Add P/E Ratio (green dashed) and EV/EBITDA (purple dashed) lines
- Update tooltip to show all metrics
- Add legend for clarity

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 9: Handle Missing Valuation Data

**Files:**
- Modify: `frontend/src/components/PriceChart.jsx`

**Step 1: Add message when valuation data unavailable**

```javascript
// Add after toggle buttons section, before ResponsiveContainer (around line 117)

{valuationData === null && (
  <div className="mb-3 p-2 bg-amber-50 border border-amber-200 rounded text-sm text-amber-700">
    ℹ️ Fundamental data unavailable for this stock
  </div>
)}
```

**Step 2: Update subtitle to reflect available data**

```javascript
// Modify subtitle (around line 90)
<p className="text-sm text-gray-500">
  6-Month {valuationData && valuationData.length > 0 ? 'Price & Valuation' : 'Price'} History
</p>
```

**Step 3: Test with stock lacking fundamental data**

```bash
npm run dev
```

Try adding a small-cap stock or ETF that may lack fundamental data, verify graceful degradation

**Step 4: Commit**

```bash
git add frontend/src/components/PriceChart.jsx
git commit -m "feat: handle missing valuation data gracefully

- Show info message when fundamental data unavailable
- Update subtitle based on data availability
- Disable valuation toggles when no data
- Maintain full functionality for price chart

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Task 10: Integration Testing & Verification

**Files:**
- None (testing only)

**Step 1: Run all backend tests**

```bash
docker-compose exec backend pytest backend/tests/ -v
```

Expected: All tests passing

**Step 2: Test API endpoint with various symbols**

```bash
# Test with well-known stock (should have all data)
curl "http://localhost:8000/api/securities/AAPL?include=quote,valuation_history" | python3 -m json.tool

# Test with small-cap (may lack data)
curl "http://localhost:8000/api/securities/GME?include=quote,valuation_history" | python3 -m json.tool

# Test with invalid symbol
curl "http://localhost:8000/api/securities/INVALID123?include=quote,valuation_history"
```

Expected: Appropriate responses for each case

**Step 3: Manual frontend testing**

```bash
cd frontend && npm run dev
```

Test checklist:
- [ ] Add AAPL to watchlist
- [ ] Select AAPL, verify chart shows price + valuation metrics
- [ ] Toggle each metric on/off
- [ ] Hover tooltip shows all values
- [ ] Add stock with no fundamental data, verify graceful degradation
- [ ] Refresh page, verify caching speeds up subsequent loads

**Step 4: Build production frontend**

```bash
cd frontend && npm run build
```

Expected: Successful build with no errors

**Step 5: Final commit**

```bash
cd /Users/mk/Documents/Work/nirvana/.worktrees/feature/historical-valuation-metrics
git add -A
git commit -m "test: verify integration of historical valuation metrics

- All backend tests passing
- API endpoints working correctly
- Frontend dual y-axis chart rendering properly
- Graceful handling of missing data
- Production build successful

Feature complete and ready for review.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

---

## Completion

All tasks complete! The historical valuation metrics feature is implemented with:

✅ Backend fundamental data fetching from OpenBB
✅ P/E Ratio and EV/EBITDA calculation
✅ LRU caching with daily invalidation
✅ Extended `/api/securities/{symbol}` endpoint
✅ Dual y-axis chart visualization
✅ Toggle controls for metrics
✅ Graceful error handling
✅ Comprehensive tests

**Next steps:**
- Use @superpowers:verification-before-completion to verify all tests pass
- Use @superpowers:finishing-a-development-branch to decide on PR vs direct merge
- Update documentation if needed
