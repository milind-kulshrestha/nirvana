"""Securities/market data routes."""
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
import logging

from app.lib import market_data

router = APIRouter()
logger = logging.getLogger(__name__)


# Pydantic schemas
class QuoteData(BaseModel):
    price: float
    change: float
    change_percent: float
    volume: int


class HistoryData(BaseModel):
    date: str
    close: float


class OHLCVData(BaseModel):
    date: str
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    close: float
    volume: Optional[int] = None


class PerformanceData(BaseModel):
    one_day_return: Optional[float] = None
    one_week_return: Optional[float] = None
    one_month_return: Optional[float] = None
    three_month_return: Optional[float] = None
    six_month_return: Optional[float] = None
    ytd_return: Optional[float] = None
    one_year_return: Optional[float] = None


class SecurityResponse(BaseModel):
    symbol: str
    name: Optional[str] = None
    quote: Optional[QuoteData] = None
    ma_200: Optional[float] = None
    history: Optional[list[HistoryData]] = None
    ohlcv: Optional[list[OHLCVData]] = None
    performance: Optional[PerformanceData] = None


def _envelope_data_or_none(env: dict, op: str, symbol: str) -> object | None:
    """Return env['data'] on success; log + return None on failure envelope."""
    if env["data"] is not None:
        return env["data"]
    err_class = env["meta"].get("error_class")
    err = env["meta"].get("error", "unavailable")
    logger.warning("%s fetch failed for %s: %s (%s)", op, symbol, err, err_class)
    return None


@router.get("/{symbol}", response_model=SecurityResponse)
async def get_security(symbol: str, include: str = "quote,ma200,history"):
    """Get security data including quote, moving average, and history.

    `include` is a comma-separated list of: quote, ma200, history, ohlcv, performance.
    Sub-fetches that fail surface as None on the response (the entire request is
    only failed if the *quote* fetch fails AND nothing else has succeeded).
    """
    symbol = symbol.upper()
    include_parts = [part.strip().lower() for part in include.split(",")]
    response_data: dict = {"symbol": symbol, "name": None}
    has_data = False

    try:
        if "quote" in include_parts:
            env = market_data.get_quote(symbol)
            data = _envelope_data_or_none(env, "quote", symbol)
            if data is not None:
                response_data["quote"] = QuoteData(**data)
                has_data = True
            elif env["meta"].get("error_class") == "SymbolNotFoundError":
                # Quote-not-found is the strongest signal that the symbol is bogus.
                raise HTTPException(status_code=404, detail=f"Symbol {symbol} not found")

        if "ma200" in include_parts:
            env = market_data.get_ma_200(symbol)
            ma_value = env["data"]  # may be None even on success
            response_data["ma_200"] = ma_value
            if ma_value is not None:
                has_data = True

        if "history" in include_parts:
            env = market_data.get_history(symbol)
            rows = _envelope_data_or_none(env, "history", symbol)
            if rows is not None:
                response_data["history"] = [HistoryData(**item) for item in rows]
                has_data = True

        if "ohlcv" in include_parts:
            env = market_data.get_ohlcv(symbol)
            rows = _envelope_data_or_none(env, "ohlcv", symbol)
            if rows is not None:
                response_data["ohlcv"] = [OHLCVData(**item) for item in rows]
                has_data = True

        if "performance" in include_parts:
            env = market_data.get_performance(symbol)
            perf = _envelope_data_or_none(env, "performance", symbol)
            if perf is not None:
                response_data["performance"] = PerformanceData(**perf)
                has_data = True

        if not has_data and "quote" in include_parts:
            # Caller asked for quote (the cardinal field) and got nothing useful.
            raise HTTPException(status_code=502, detail=f"No data available for {symbol}")

        return SecurityResponse(**response_data)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error fetching {symbol}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/{symbol}/insider-trades")
async def get_insider_trades(symbol: str):
    """Insider trading data (Form 4) for a symbol with rolling 3-month summary."""
    symbol = symbol.upper()
    env = market_data.get_insider_trading(symbol)
    trades = env["data"] or []

    cutoff = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
    recent = [t for t in trades if t.get("date") and t["date"] >= cutoff]

    buys = [t for t in recent if t["transaction_type"] == "buy"]
    sells = [t for t in recent if t["transaction_type"] == "sell"]

    buy_value = sum(t["value"] for t in buys if t["value"] is not None)
    sell_value = sum(t["value"] for t in sells if t["value"] is not None)

    return {
        "summary": {
            "total_buys": len(buys),
            "total_sells": len(sells),
            "buy_value": buy_value,
            "sell_value": sell_value,
            "net_value": buy_value - sell_value,
            "period": "3m",
        },
        "trades": trades,
    }


@router.get("/{symbol}/fundamentals")
async def get_fundamentals_route(symbol: str):
    """Company fundamentals (profile + key metrics)."""
    symbol = symbol.upper()
    env = market_data.get_fundamentals(symbol)
    if env["data"] is None:
        raise HTTPException(status_code=404, detail=env["meta"].get("error", f"No fundamentals for {symbol}"))
    return env["data"]


@router.get("/{symbol}/earnings")
async def get_earnings_route(symbol: str):
    """Quarterly earnings actuals (forward estimates dropped — yfinance doesn't provide them)."""
    symbol = symbol.upper()
    env = market_data.get_earnings(symbol)
    if env["data"] is None:
        raise HTTPException(status_code=404, detail=env["meta"].get("error", f"No earnings for {symbol}"))
    return env["data"]
