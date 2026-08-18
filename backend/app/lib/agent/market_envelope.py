"""Canonical market data envelope (F-C2 / IP6 / IP9).

Every market-data tool wraps its result in this envelope so the agent
can reason over data freshness before recommending mutations.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class MarketMeta:
    """Freshness metadata for a market data result."""

    symbol: str
    as_of: datetime
    source: str
    ttl_seconds: int
    is_stale: bool
    # When set, freshness is judged against this absolute instant (e.g. the
    # next quarterly filing) instead of ttl_seconds. Must be timezone-aware.
    expires_at: datetime | None = None


def wrap_market_result(
    data: Any,
    *,
    symbol: str,
    source: str,
    ttl_seconds: int,
    fetched_at: datetime | None = None,
    expires_at: datetime | None = None,
    error: str | None = None,
    error_class: str | None = None,
) -> dict:
    """Wrap a market data result in the canonical envelope.

    Args:
        data: The raw market data (dict or list). May be None on failure.
        symbol: Ticker symbol.
        source: Data source (e.g. "yfinance", "sec_edgar", "cache", "unavailable").
        ttl_seconds: Expected time-to-live in seconds.
        fetched_at: When the data was fetched (UTC). Defaults to now.
        error: Optional human-readable error message (failure envelope).
        error_class: Optional exception class name (e.g. "SymbolNotFoundError").
            Routes can switch on this to choose HTTP status; agents can
            distinguish "symbol not found" from "all providers unavailable".

    Returns:
        ``{"data": ..., "meta": {"symbol", "as_of", "source", "ttl_seconds", "is_stale", ["error", "error_class"]}}``

        When `error` is provided, the envelope is a failure envelope:
        `data` is typically None and `is_stale` is True.
    """
    now = datetime.now(timezone.utc)
    if fetched_at is None:
        fetched_at = now

    if error is not None:
        is_stale = True
    elif expires_at is not None:
        # Absolute expiry (e.g. next quarterly filing) wins over ttl_seconds.
        is_stale = now > expires_at
    else:
        age_seconds = (now - fetched_at).total_seconds()
        is_stale = age_seconds > ttl_seconds

    meta: dict[str, Any] = {
        "symbol": symbol,
        "as_of": fetched_at.isoformat(),
        "source": source,
        "ttl_seconds": ttl_seconds,
        "is_stale": is_stale,
        "expires_at": expires_at.isoformat() if expires_at is not None else None,
    }
    if error is not None:
        meta["error"] = error
    if error_class is not None:
        meta["error_class"] = error_class

    return {"data": data, "meta": meta}
