"""Provider Protocol contracts and shared error types.

Providers return raw protocol shapes (dicts/lists). The orchestrator at
`app.lib.market_data` wraps every return path — successful or failed — in the
market envelope. Callers (routes, agent tools) consume already-wrapped
envelopes and never call `wrap_market_result` directly.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class ProviderError(Exception):
    """Base for all provider failures.

    The orchestrator catches `ProviderError` and walks to the next provider
    in the chain. Any other exception type is treated as a programmer error
    and surfaces to the caller unchanged.
    """


class SymbolNotFoundError(ProviderError):
    """The provider returned no data for the symbol (404-equivalent)."""


class ProviderTimeoutError(ProviderError):
    """The provider exceeded its per-call timeout."""


class ProviderUnavailableError(ProviderError):
    """All providers in the chain failed; orchestrator gives up.

    Raised by the orchestrator (not by individual providers) after walking
    the full chain without a successful result.
    """


# ---------------------------------------------------------------------------
# Protocol contracts
# ---------------------------------------------------------------------------

@runtime_checkable
class QuoteProvider(Protocol):
    """Real-time (or near-real-time) quote."""

    def get_quote(self, symbol: str) -> dict:
        """Return ``{"price", "change", "change_percent", "volume"}``.

        Raises:
            SymbolNotFoundError: symbol not recognized or no data.
            ProviderTimeoutError: upstream timed out.
        """
        ...


@runtime_checkable
class HistoryProvider(Protocol):
    """Historical price series and derived series-summary statistics."""

    def get_history(
        self, symbol: str, months: int = 6, adjusted: bool = False
    ) -> list[dict]:
        """Return ``[{"date": "YYYY-MM-DD", "close": float}, ...]`` (oldest first)."""
        ...

    def get_ohlcv(self, symbol: str, days: int = 365) -> list[dict]:
        """Return ``[{"date", "open", "high", "low", "close", "volume"}, ...]`` (oldest first).

        OHLC fields and volume may be None per-row when the upstream omits them.
        """
        ...

    def get_ma_200(self, symbol: str) -> float | None:
        """Return the 200-day simple moving average, or None if <200 trading days available."""
        ...

    def get_performance(self, symbol: str) -> dict:
        """Return multi-period returns.

        Keys: ``one_day_return``, ``one_week_return``, ``one_month_return``,
        ``three_month_return``, ``six_month_return``, ``ytd_return``,
        ``one_year_return``. Values are floats (percent, e.g. 0.0123 = 1.23%)
        or None when the period is unavailable.
        """
        ...


@runtime_checkable
class FundamentalsProvider(Protocol):
    """Company profile, valuation/profitability/health metrics, and earnings history."""

    def get_fundamentals(self, symbol: str) -> dict:
        """Return company profile + key metrics.

        Stable keys (any may be None): ``company_name``, ``sector``, ``industry``,
        ``description``, ``ceo``, ``employees``, ``website``, ``market_cap``,
        ``enterprise_value``, ``pe_ratio``, ``ev_to_ebitda``, ``ev_to_sales``,
        ``roe``, ``roa``, ``roic``, ``current_ratio``, ``free_cash_flow_yield``,
        ``dividend_yield``, ``beta``, ``52w_range``.
        """
        ...

    def get_earnings(self, symbol: str) -> dict:
        """Return ``{"quarterly": [...]}`` — quarterly EPS / revenue actuals (most-recent first).

        Each row: ``date``, ``period``, ``fiscal_year``, ``revenue``, ``net_income``,
        ``eps``, ``eps_diluted``. Forward analyst estimates are not provided
        (FMP-only feature dropped during the openbb -> yfinance migration).
        """
        ...


@runtime_checkable
class FilingsProvider(Protocol):
    """SEC filings — currently insider trading (Form 4)."""

    def get_insider_trading(self, symbol: str) -> list[dict]:
        """Return Form 4 insider transactions (most-recent first, capped at 20).

        Each row: ``date`` (YYYY-MM-DD), ``insider_name`` (str | None),
        ``insider_title`` (str | None), ``transaction_type`` ("buy" | "sell"),
        ``shares`` (int | None), ``value`` (float | None — shares × price).
        """
        ...
