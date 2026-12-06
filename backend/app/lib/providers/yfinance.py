"""yfinance provider implementing Quote, History, and Fundamentals protocols.

Returns raw protocol shapes (dicts/lists). Envelope wrapping is the
orchestrator's responsibility (`app.lib.market_data`).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, TypeVar

import yfinance as yf

from app.lib.providers.base import (
    ProviderError,
    ProviderTimeoutError,
    SymbolNotFoundError,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

# Single shared executor — yfinance calls are I/O-bound. Bounded so a
# misbehaving symbol can't spawn unlimited threads.
_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="yfinance")

DEFAULT_TIMEOUT_S = 15.0


def _with_timeout(fn: Callable[[], T], timeout_s: float, symbol: str) -> T:
    """Run a yfinance call with a wall-clock timeout.

    Translates network/timeout exceptions to ProviderTimeoutError and
    other failures to ProviderError. SymbolNotFoundError surfaces unchanged.
    """
    future = _executor.submit(fn)
    try:
        return future.result(timeout=timeout_s)
    except FuturesTimeoutError as exc:
        future.cancel()
        raise ProviderTimeoutError(
            f"yfinance call for {symbol} exceeded {timeout_s}s"
        ) from exc
    except SymbolNotFoundError:
        raise
    except Exception as exc:
        msg = str(exc).lower()
        if "timeout" in msg or "timed out" in msg:
            raise ProviderTimeoutError(f"yfinance timed out for {symbol}") from exc
        raise ProviderError(f"yfinance error for {symbol}: {exc}") from exc


def _fast_info_attr(fast_info: Any, *names: str) -> Any:
    """Read the first attribute that exists on a yfinance fast_info object."""
    for name in names:
        try:
            value = getattr(fast_info, name)
        except (AttributeError, KeyError):
            continue
        if value is not None:
            return value
    return None


class YFinanceProvider:
    """Concrete provider backed by the `yfinance` library.

    Conforms to QuoteProvider, HistoryProvider, and FundamentalsProvider.
    """

    name = "yfinance"

    def __init__(self, timeout_s: float = DEFAULT_TIMEOUT_S):
        self.timeout_s = timeout_s

    # ------------------------------------------------------------------
    # QuoteProvider
    # ------------------------------------------------------------------

    def get_quote(self, symbol: str) -> dict:
        def _fetch() -> dict:
            ticker = yf.Ticker(symbol)
            fi = ticker.fast_info
            last_price = _fast_info_attr(fi, "lastPrice", "last_price")
            prev_close = _fast_info_attr(
                fi, "previousClose", "regularMarketPreviousClose", "previous_close"
            )
            volume = _fast_info_attr(fi, "lastVolume", "last_volume")

            if last_price is None:
                raise SymbolNotFoundError(f"Symbol {symbol} not found")

            price = float(last_price)
            if prev_close is not None and prev_close != 0:
                change = price - float(prev_close)
                change_percent = (change / float(prev_close)) * 100.0
            else:
                change = 0.0
                change_percent = 0.0

            return {
                "price": round(price, 4),
                "change": round(change, 4),
                "change_percent": round(change_percent, 4),
                "volume": int(volume) if volume is not None else 0,
            }

        return _with_timeout(_fetch, self.timeout_s, symbol)

    # ------------------------------------------------------------------
    # HistoryProvider
    # ------------------------------------------------------------------

    def get_history(
        self, symbol: str, months: int = 6, adjusted: bool = False
    ) -> list[dict]:
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=months * 31)

        def _fetch() -> list[dict]:
            df = yf.Ticker(symbol).history(
                start=start.strftime("%Y-%m-%d"),
                end=end.strftime("%Y-%m-%d"),
                interval="1d",
                auto_adjust=False,
            )
            if df is None or df.empty:
                raise SymbolNotFoundError(f"No historical data for {symbol}")
            # Adj Close folds in dividends/splits — total return, which factor
            # research needs (bond ETFs pay most of their return as coupons).
            col = "Adj Close" if adjusted else "Close"
            return [
                {"date": idx.strftime("%Y-%m-%d"), "close": float(row[col])}
                for idx, row in df.iterrows()
                if row[col] == row[col]  # filter NaN
            ]

        return _with_timeout(_fetch, self.timeout_s, symbol)

    def get_ohlcv(self, symbol: str, days: int = 365) -> list[dict]:
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=days)

        def _fetch() -> list[dict]:
            df = yf.Ticker(symbol).history(
                start=start.strftime("%Y-%m-%d"),
                end=end.strftime("%Y-%m-%d"),
                interval="1d",
                auto_adjust=False,
            )
            if df is None or df.empty:
                raise SymbolNotFoundError(f"No OHLCV data for {symbol}")
            rows: list[dict] = []
            for idx, row in df.iterrows():
                close = row["Close"]
                if close != close:  # NaN
                    continue
                rows.append(
                    {
                        "date": idx.strftime("%Y-%m-%d"),
                        "open": float(row["Open"])
                        if row["Open"] == row["Open"]
                        else None,
                        "high": float(row["High"])
                        if row["High"] == row["High"]
                        else None,
                        "low": float(row["Low"]) if row["Low"] == row["Low"] else None,
                        "close": float(close),
                        "volume": int(row["Volume"])
                        if row["Volume"] == row["Volume"]
                        else None,
                    }
                )
            return rows

        return _with_timeout(_fetch, self.timeout_s, symbol)

    def get_ma_200(self, symbol: str) -> float | None:
        # yfinance fast_info exposes a precomputed 200-day average.
        def _fetch() -> float | None:
            fi = yf.Ticker(symbol).fast_info
            ma = _fast_info_attr(fi, "twoHundredDayAverage", "two_hundred_day_average")
            if ma is None:
                return None
            try:
                return round(float(ma), 2)
            except (TypeError, ValueError):
                return None

        try:
            ma = _with_timeout(_fetch, self.timeout_s, symbol)
            if ma is not None:
                return ma
        except ProviderError:
            # Fall through to manual computation
            pass

        # Fallback: compute from 250 days of history.
        ohlcv = self.get_ohlcv(symbol, days=380)
        closes = [row["close"] for row in ohlcv if row.get("close") is not None]
        if len(closes) < 200:
            return None
        return round(sum(closes[-200:]) / 200, 2)

    def get_performance(self, symbol: str) -> dict:
        # Pull 1y of OHLCV once and derive every period from the same series.
        ohlcv = self.get_ohlcv(symbol, days=400)
        if not ohlcv:
            raise SymbolNotFoundError(f"No performance data for {symbol}")

        closes = [
            (row["date"], row["close"]) for row in ohlcv if row.get("close") is not None
        ]
        if not closes:
            raise SymbolNotFoundError(f"No performance data for {symbol}")

        last_date, last_close = closes[-1]

        def _return_n_back(n: int) -> float | None:
            if len(closes) <= n:
                return None
            _, base = closes[-1 - n]
            if not base:
                return None
            return round((last_close - base) / base, 6)

        def _ytd() -> float | None:
            try:
                last_dt = datetime.strptime(last_date, "%Y-%m-%d")
            except ValueError:
                return None
            year_start = datetime(last_dt.year, 1, 1)
            for date_str, close in closes:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
                if dt >= year_start and close:
                    return round((last_close - close) / close, 6)
            return None

        return {
            "one_day_return": _return_n_back(1),
            "one_week_return": _return_n_back(5),
            "one_month_return": _return_n_back(21),
            "three_month_return": _return_n_back(63),
            "six_month_return": _return_n_back(126),
            "ytd_return": _ytd(),
            "one_year_return": _return_n_back(252),
        }

    # ------------------------------------------------------------------
    # FundamentalsProvider
    # ------------------------------------------------------------------

    def get_fundamentals(self, symbol: str) -> dict:
        def _fetch() -> dict:
            ticker = yf.Ticker(symbol)
            info = ticker.info or {}
            if (
                not info
                or "symbol" not in info
                and "shortName" not in info
                and "longName" not in info
            ):
                raise SymbolNotFoundError(f"No fundamentals for {symbol}")

            officers = info.get("companyOfficers") or []
            ceo = None
            for officer in officers:
                title = (officer.get("title") or "").lower()
                if "ceo" in title or "chief executive" in title:
                    ceo = officer.get("name")
                    break

            mcap = info.get("marketCap")
            fcf = info.get("freeCashflow")
            fcf_yield = (fcf / mcap) if (mcap and fcf) else None

            low_52 = info.get("fiftyTwoWeekLow")
            high_52 = info.get("fiftyTwoWeekHigh")
            range_52 = (
                f"{low_52} - {high_52}"
                if (low_52 is not None and high_52 is not None)
                else None
            )

            return {
                "company_name": info.get("longName") or info.get("shortName"),
                "sector": info.get("sector"),
                "industry": info.get("industry"),
                "description": info.get("longBusinessSummary"),
                "ceo": ceo,
                "employees": info.get("fullTimeEmployees"),
                "website": info.get("website"),
                "market_cap": mcap,
                "enterprise_value": info.get("enterpriseValue"),
                "pe_ratio": info.get("trailingPE"),
                "ev_to_ebitda": info.get("enterpriseToEbitda"),
                "ev_to_sales": info.get("enterpriseToRevenue"),
                "roe": info.get("returnOnEquity"),
                "roa": info.get("returnOnAssets"),
                "roic": None,  # not exposed by yfinance.info
                "current_ratio": info.get("currentRatio"),
                "free_cash_flow_yield": fcf_yield,
                "dividend_yield": info.get("dividendYield"),
                "beta": info.get("beta"),
                "52w_range": range_52,
            }

        return _with_timeout(_fetch, self.timeout_s, symbol)

    def get_earnings(self, symbol: str) -> dict:
        def _fetch() -> dict:
            ticker = yf.Ticker(symbol)
            df = ticker.quarterly_income_stmt
            if df is None or df.empty:
                raise SymbolNotFoundError(f"No earnings data for {symbol}")

            # quarterly_income_stmt: columns are quarter-end Timestamps,
            # rows are line items (Total Revenue, Net Income, Basic EPS, Diluted EPS).
            rows: list[dict] = []
            for ts in df.columns:
                date_str = (
                    ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)
                )
                col = df[ts]

                def _val(*names: str) -> float | None:
                    for n in names:
                        if n in col.index:
                            v = col[n]
                            if v == v and v is not None:  # not NaN
                                try:
                                    return float(v)
                                except (TypeError, ValueError):
                                    return None
                    return None

                revenue = _val("Total Revenue", "TotalRevenue", "Revenue")
                net_income = _val(
                    "Net Income", "NetIncome", "Net Income Common Stockholders"
                )
                eps = _val("Basic EPS", "BasicEPS")
                eps_diluted = _val("Diluted EPS", "DilutedEPS")

                # Skip rows that are entirely empty.
                if revenue is None and net_income is None and eps is None:
                    continue

                year = ts.year if hasattr(ts, "year") else None
                rows.append(
                    {
                        "date": date_str,
                        "period": "Q",
                        "fiscal_year": str(year) if year else "",
                        "revenue": revenue,
                        "net_income": net_income,
                        "eps": eps,
                        "eps_diluted": eps_diluted,
                    }
                )

            if not rows:
                raise SymbolNotFoundError(f"No earnings rows for {symbol}")

            # quarterly_income_stmt columns are most-recent first; preserve.
            return {"quarterly": rows}

        return _with_timeout(_fetch, self.timeout_s, symbol)

    # ------------------------------------------------------------------
    # Earnings calendar (next scheduled report date)
    # ------------------------------------------------------------------

    def get_earnings_calendar(self, symbol: str) -> dict | None:
        """Return the next scheduled earnings date for *symbol*.

        Shape: ``{"date": "YYYY-MM-DD", "eps_estimate": float | None}`` using
        the earliest entry in yfinance's ``Ticker.calendar``. Returns ``None``
        when no upcoming earnings date is published.
        """

        def _fetch() -> dict | None:
            cal = yf.Ticker(symbol).calendar or {}
            if not isinstance(cal, dict):
                return None

            dates = cal.get("Earnings Date") or cal.get("Earnings Dates")
            if not dates:
                return None
            if not isinstance(dates, (list, tuple)):
                dates = [dates]

            parsed: list[str] = []
            for d in dates:
                if hasattr(d, "strftime"):
                    parsed.append(d.strftime("%Y-%m-%d"))
                elif isinstance(d, str) and d:
                    parsed.append(d[:10])
            if not parsed:
                return None

            estimate = cal.get("Earnings Average")
            try:
                estimate = float(estimate) if estimate is not None else None
            except (TypeError, ValueError):
                estimate = None

            return {"date": min(parsed), "eps_estimate": estimate}

        return _with_timeout(_fetch, self.timeout_s, symbol)
