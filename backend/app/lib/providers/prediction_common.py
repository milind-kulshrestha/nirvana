"""Shared normalization helpers for prediction-market providers.

Both providers emit the same fully-computed market dict so the orchestrator
(`app.lib.prediction_markets`), analytics, and tools never branch on platform:

    {platform, market_id, ticker, event_ticker, question, category, status,
     yes_bid, yes_ask, no_bid, no_ask, yes_mid, no_mid, yes_spread,
     last_price, outcome_prices, volume, volume_24h, liquidity, open_interest,
     close_time, days_until_close, url}

All prices are probabilities on the 0-1 scale. Liquidity is USD. Volume is
platform-native (USD notional on Polymarket, contract count on Kalshi).
"""

from __future__ import annotations

from datetime import datetime, timezone

# Normalized status vocabulary shared by both platforms.
STATUSES = ("pending", "active", "closed", "settled", "suspended", "cancelled")


def normalize_price(value, scale: str = "0-1") -> float | None:
    """Normalize a price to the 0-1 probability scale ("cents" divides by 100)."""
    if value is None:
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price / 100.0 if scale == "cents" else price


def parse_close_time(raw: str | None) -> tuple[str | None, float | None]:
    """Return (ISO close_time, days_until_close) from a platform timestamp."""
    if not raw:
        return None, None
    try:
        close = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None, None
    if close.tzinfo is None:
        close = close.replace(tzinfo=timezone.utc)
    days = (close - datetime.now(timezone.utc)).total_seconds() / 86400.0
    return close.isoformat(), round(days, 2)


def derive_price_fields(market: dict) -> dict:
    """Fill yes_mid / no_mid / yes_spread from bid/ask (or fallbacks), in place."""
    yes_bid, yes_ask = market.get("yes_bid"), market.get("yes_ask")

    yes_mid = None
    if yes_bid is not None and yes_ask is not None:
        yes_mid = (yes_bid + yes_ask) / 2.0
    elif market.get("last_price") is not None:
        yes_mid = market["last_price"]
    elif market.get("outcome_prices"):
        yes_mid = market["outcome_prices"][0]

    market["yes_mid"] = yes_mid
    market["no_mid"] = round(1.0 - yes_mid, 6) if yes_mid is not None else None
    market["yes_spread"] = (
        round(yes_ask - yes_bid, 6)
        if yes_bid is not None and yes_ask is not None
        else None
    )
    return market
