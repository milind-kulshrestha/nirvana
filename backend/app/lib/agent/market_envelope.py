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


def wrap_market_result(
    data: Any,
    *,
    symbol: str,
    source: str,
    ttl_seconds: int,
    fetched_at: datetime | None = None,
) -> dict:
    """Wrap a market data result in the canonical envelope.

    Args:
        data: The raw market data (dict or list).
        symbol: Ticker symbol.
        source: Data source (e.g. "fmp", "openbb", "cache").
        ttl_seconds: Expected time-to-live in seconds.
        fetched_at: When the data was fetched (UTC). Defaults to now.

    Returns:
        ``{"data": ..., "meta": {"symbol", "as_of", "source", "ttl_seconds", "is_stale"}}``
    """
    now = datetime.now(timezone.utc)
    if fetched_at is None:
        fetched_at = now

    age_seconds = (now - fetched_at).total_seconds()
    is_stale = age_seconds > ttl_seconds

    return {
        "data": data,
        "meta": {
            "symbol": symbol,
            "as_of": fetched_at.isoformat(),
            "source": source,
            "ttl_seconds": ttl_seconds,
            "is_stale": is_stale,
        },
    }
