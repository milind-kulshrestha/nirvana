"""Polymarket provider — public Gamma API (no auth).

Returns raw normalized market dicts; envelope wrapping is the orchestrator's
responsibility (`app.lib.prediction_markets`).

Gamma quirks handled here so nothing downstream sees them:
- ``outcomePrices`` arrives as a JSON-encoded *string* (``'["0.65", "0.35"]'``).
- ``volume`` / ``liquidity`` arrive as numbers-in-strings.
- Prices (``bestBid``/``bestAsk``) are already on the 0-1 scale.
"""

from __future__ import annotations

import json
import logging

import httpx

from app.lib.providers.base import (
    ProviderError,
    ProviderTimeoutError,
    SymbolNotFoundError,
)
from app.lib.providers.prediction_common import derive_price_fields, parse_close_time

logger = logging.getLogger(__name__)

_GAMMA_URL = "https://gamma-api.polymarket.com"


def _to_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _status(raw: dict) -> str:
    """Map Polymarket's boolean-flag combination to the normalized vocabulary.

    ``resolvedBy`` is the resolution-oracle address and is set on all Gamma
    markets from creation — it only implies "settled" once the market closed.
    """
    if raw.get("closed") and raw.get("resolvedBy"):
        return "settled"
    if raw.get("archived"):
        return "cancelled"
    if raw.get("closed"):
        return "closed"
    if raw.get("active"):
        return "active"
    return "pending"


def _normalize_market(raw: dict) -> dict:
    outcome_prices = None
    op = raw.get("outcomePrices")
    if op is not None:
        try:
            parsed = json.loads(op) if isinstance(op, str) else op
            outcome_prices = [float(p) for p in parsed]
        except (ValueError, TypeError):
            outcome_prices = None

    yes_bid = _to_float(raw.get("bestBid"))
    yes_ask = _to_float(raw.get("bestAsk"))
    close_time, days_until_close = parse_close_time(raw.get("endDate"))
    slug = raw.get("slug")

    market = {
        "platform": "polymarket",
        "market_id": str(raw.get("id")),
        "ticker": None,
        "event_ticker": (raw.get("events") or [{}])[0].get("ticker"),
        "question": raw.get("question"),
        "category": raw.get("category"),
        "status": _status(raw),
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        # Binary market: the NO side is the complement of the YES side.
        "no_bid": round(1.0 - yes_ask, 6) if yes_ask is not None else None,
        "no_ask": round(1.0 - yes_bid, 6) if yes_bid is not None else None,
        "last_price": _to_float(raw.get("lastTradePrice")),
        "outcome_prices": outcome_prices,
        "volume": _to_float(raw.get("volume")),
        "volume_24h": _to_float(raw.get("volume24hr")),
        "liquidity": _to_float(raw.get("liquidity")),
        "open_interest": None,
        "close_time": close_time,
        "days_until_close": days_until_close,
        "url": f"https://polymarket.com/market/{slug}" if slug else None,
    }
    return derive_price_fields(market)


class PolymarketProvider:
    """Prediction-market provider backed by Polymarket's public Gamma API."""

    name = "polymarket"

    def __init__(self, timeout_s: float = 10.0):
        self.timeout_s = timeout_s

    def get_markets(
        self, status: str = "active", query: str | None = None, limit: int = 50
    ) -> list[dict]:
        """Return normalized markets, optionally substring-filtered by ``query``.

        Gamma has no text-search param on /markets, so ``query`` filters
        client-side over an oversized page ordered by 24h volume.
        """
        params: dict = {
            "limit": max(limit * 4, 100) if query else limit,
            "order": "volume24hr",
            "ascending": False,
        }
        if status == "active":
            params.update({"active": True, "closed": False, "archived": False})
        elif status == "closed":
            params["closed"] = True

        try:
            resp = httpx.get(
                f"{_GAMMA_URL}/markets", params=params, timeout=self.timeout_s
            )
            resp.raise_for_status()
            raw_markets = resp.json()
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Polymarket Gamma timeout") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Polymarket Gamma error: {exc}") from exc

        markets = [_normalize_market(raw) for raw in raw_markets]
        if query:
            q = query.lower()
            markets = [m for m in markets if q in (m["question"] or "").lower()]
        return markets[:limit]

    def get_market(self, market_id: str) -> dict:
        try:
            resp = httpx.get(
                f"{_GAMMA_URL}/markets/{market_id}", timeout=self.timeout_s
            )
            if resp.status_code == 404:
                raise SymbolNotFoundError(f"Polymarket market {market_id!r} not found")
            resp.raise_for_status()
            return _normalize_market(resp.json())
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Polymarket Gamma timeout") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                raise SymbolNotFoundError(
                    f"Polymarket market {market_id!r} not found"
                ) from exc
            raise ProviderError(f"Polymarket Gamma error: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Polymarket Gamma error: {exc}") from exc
