"""Prediction-markets orchestrator — Polymarket + Kalshi.

Parallel sibling of `app.lib.market_data` for prediction markets. The provider
chain there exists for redundant sources of the same symbol-keyed data;
Polymarket and Kalshi are *disjoint* datasets keyed by platform-specific IDs,
so there is no chain — but the two invariants that matter are preserved:

- Every public function returns a wrapped envelope; this module is the only
  layer that calls ``wrap_market_result``.
- Flow is cache-check -> fetch -> cache-write -> envelope, per ``get_quote``.

Envelope ``symbol`` is platform-qualified (``polymarket:512329``,
``kalshi:KXHIGHNY-26JUL07``). Alert-facing symbols use the short prefixes
``PM:<id>`` / ``KX:<ticker>`` (see ``get_market_price``); IDs are
case-sensitive and never upper-cased.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.lib import market_cache
from app.lib.agent.market_envelope import wrap_market_result
from app.lib.providers.base import ProviderError

logger = logging.getLogger(__name__)

PLATFORMS = ("polymarket", "kalshi")
_PREFIX_TO_PLATFORM = {"PM": "polymarket", "KX": "kalshi"}

_TTL_MARKET = 5 * 60  # prediction prices move fast; 5 min

_providers: dict[str, object] = {}


def _get_provider(platform: str):
    """Lazily construct and memoize the provider for ``platform``."""
    if platform not in _providers:
        if platform == "polymarket":
            from app.lib.providers.polymarket import PolymarketProvider

            _providers[platform] = PolymarketProvider()
        elif platform == "kalshi":
            from app.lib.providers.kalshi import KalshiProvider

            _providers[platform] = KalshiProvider()
        else:
            raise ProviderError(f"Unknown prediction-market platform {platform!r}")
    return _providers[platform]


def _failure_envelope(symbol: str, exc: Exception) -> dict:
    return wrap_market_result(
        data=None,
        symbol=symbol,
        source="unavailable",
        ttl_seconds=0,
        error=str(exc),
        error_class=type(exc).__name__,
    )


def get_market(platform: str, market_id: str) -> dict:
    """Return a market-detail envelope for one platform-specific market."""
    symbol = f"{platform}:{market_id}"

    if platform not in PLATFORMS:
        return _failure_envelope(
            symbol, ProviderError(f"Unknown prediction-market platform {platform!r}")
        )

    cached = market_cache.get_cached_prediction_market(platform, market_id)
    if cached is not None:
        fetched_at = market_cache.get_prediction_market_fetched_at(
            platform, market_id
        ) or datetime.now(timezone.utc)
        return wrap_market_result(
            data=cached,
            symbol=symbol,
            source="cache",
            ttl_seconds=_TTL_MARKET,
            fetched_at=fetched_at,
        )

    try:
        data = _get_provider(platform).get_market(market_id)
    except ProviderError as exc:
        return _failure_envelope(symbol, exc)

    try:
        market_cache.cache_prediction_market(platform, market_id, data)
    except Exception:
        logger.debug(
            "Cache write failed for prediction market %s", symbol, exc_info=True
        )

    return wrap_market_result(
        data=data, symbol=symbol, source=platform, ttl_seconds=_TTL_MARKET
    )


def get_markets(
    platform: str | None = None,
    status: str = "active",
    query: str | None = None,
    limit: int = 50,
) -> dict:
    """Return a market-list envelope; ``platform=None`` merges both platforms.

    A single failing platform degrades gracefully: its error is noted in
    ``meta.error`` while the other platform's rows are still returned. Only
    when every requested platform fails is the envelope a failure envelope.
    """
    platforms = [platform] if platform else list(PLATFORMS)
    for p in platforms:
        if p not in PLATFORMS:
            return _failure_envelope(
                p, ProviderError(f"Unknown prediction-market platform {p!r}")
            )

    markets: list[dict] = []
    errors: list[str] = []
    for p in platforms:
        try:
            markets.extend(
                _get_provider(p).get_markets(status=status, query=query, limit=limit)
            )
        except ProviderError as exc:
            logger.info("prediction_markets: %s unavailable: %s", p, exc)
            errors.append(f"{p}: {exc}")

    symbol = platform or "all"
    if not markets and errors:
        return _failure_envelope(symbol, ProviderError("; ".join(errors)))

    # Write-through so market detail lookups hit cache.
    for m in markets:
        try:
            market_cache.cache_prediction_market(m["platform"], m["market_id"], m)
        except Exception:
            logger.debug("Cache write failed during list", exc_info=True)

    markets.sort(key=lambda m: m.get("volume_24h") or 0, reverse=True)
    source = platform or "+".join(PLATFORMS)
    env = wrap_market_result(
        data=markets[: limit if platform else limit * 2],
        symbol=symbol,
        source=source,
        ttl_seconds=_TTL_MARKET,
    )
    if errors:
        env["meta"]["error"] = "; ".join(errors)
    return env


def get_market_price(prefixed_symbol: str) -> dict:
    """Return a quote-shaped envelope (``data.price`` = YES mid) for alerts.

    ``prefixed_symbol`` is ``PM:<market_id>`` or ``KX:<ticker>``. The ID part
    is case-sensitive and passed through untouched.
    """
    prefix, _, market_id = prefixed_symbol.partition(":")
    platform = _PREFIX_TO_PLATFORM.get(prefix.upper())
    if not platform or not market_id:
        return _failure_envelope(
            prefixed_symbol,
            ProviderError(
                f"Not a prediction-market symbol: {prefixed_symbol!r} "
                "(expected PM:<market_id> or KX:<ticker>)"
            ),
        )

    env = get_market(platform, market_id)
    if env["data"] is None:
        return env

    market = env["data"]
    price = market.get("yes_mid")
    if price is None:
        return _failure_envelope(
            prefixed_symbol, ProviderError(f"No YES price for {prefixed_symbol}")
        )

    return wrap_market_result(
        data={"price": price, "question": market.get("question"), "market": market},
        symbol=prefixed_symbol,
        source=env["meta"]["source"],
        ttl_seconds=_TTL_MARKET,
        fetched_at=datetime.fromisoformat(env["meta"]["as_of"]),
    )
