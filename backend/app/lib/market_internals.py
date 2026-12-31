"""Market internals & regime composite (issue #181, design 2026-07-20 §2.A).

One deterministic 0..100 risk-on/off score from Yahoo-only inputs, returned as
schema A: ``{as_of, regime, score, components[], meta}``. Consumes
``market_data.*`` envelopes — never wraps. A component whose input is errored,
stale or missing is flagged ``stale:true``, excluded from the score (weights
renormalize over the rest) and listed in ``meta.inputs_stale``; all stale ⇒
``regime:"neutral"``, ``score:None``.

Config resolves env ``NIRVANA_MARKET_INTERNALS`` (JSON) →
``~/.nirvana/market_internals.json`` → ``DEFAULT_CONFIG``, merged per section.
"""

from __future__ import annotations

import copy
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from app.lib import market_cache, market_data

logger = logging.getLogger(__name__)

CONFIG_PATH = Path.home() / ".nirvana" / "market_internals.json"

INTERNALS_SYMBOLS = {
    "vix": "^VIX",
    "trend_spx": "^GSPC",
    "trend_ixic": "^IXIC",
    "rates_10y": "^TNX",
}
# ponytail: starter weights are a guess — the knob is the point, tune on real data.
COMPONENT_WEIGHTS = {
    "vix": 30,
    "trend_spx": 25,
    "breadth": 20,
    "trend_ixic": 15,
    "rates_10y": 10,
}
DEFAULT_CONFIG = {
    "symbols": INTERNALS_SYMBOLS,
    "weights": COMPONENT_WEIGHTS,
    # [input that maps to 0, input that maps to 100]; linear, clamped.
    "scales": {
        "vix": [35, 12],  # index points
        "trend_spx": [-0.10, 0.10],  # last / 200DMA - 1
        "trend_ixic": [-0.10, 0.10],
        "breadth": [0, 1],  # fraction of watchlist > 200DMA
        "rates_10y": [50, -50],  # 10Y 20-trading-day change, bp
    },
    "bands": {"risk_on": 60, "risk_off": 40},
    "breadth_min_symbols": 3,
}

LABELS = {
    "vix": "Volatility (VIX)",
    "trend_spx": "S&P vs 200DMA",
    "trend_ixic": "Nasdaq vs 200DMA",
    "breadth": "% of watchlist >200DMA",
    "rates_10y": "10Y yield 20d change (bp)",
}


def load_config() -> dict:
    """env → ~/.nirvana/market_internals.json → default, merged per section."""
    from app.config import settings

    config = copy.deepcopy(DEFAULT_CONFIG)
    overrides = []
    try:
        overrides.append(json.loads(CONFIG_PATH.read_text()))
    except FileNotFoundError:
        pass
    except (OSError, json.JSONDecodeError):
        logger.warning("market_internals: unreadable config file", exc_info=True)
    if settings.MARKET_INTERNALS_JSON:
        try:
            overrides.append(json.loads(settings.MARKET_INTERNALS_JSON))
        except json.JSONDecodeError:
            logger.warning("market_internals: bad NIRVANA_MARKET_INTERNALS json")
    for override in overrides:
        for section, value in override.items():
            if isinstance(value, dict) and isinstance(config.get(section), dict):
                config[section].update(value)
            else:
                config[section] = value
    return config


def _ok(env: dict):
    """Envelope data if fresh and error-free, else None."""
    meta = env.get("meta") or {}
    if meta.get("error") or meta.get("is_stale") or env.get("data") is None:
        return None
    return env["data"]


def _price(symbol: str) -> float | None:
    data = _ok(market_data.get_quote(symbol))
    return data.get("price") if isinstance(data, dict) else None


def _trend(symbol: str) -> float | None:
    last = _price(symbol)
    if last is None:
        return None
    ma = _ok(market_data.get_ma_200(symbol))
    if not ma:
        return None
    return last / ma - 1


def _rates_change_bp(symbol: str) -> float | None:
    """^TNX is yield percent (4.21 = 4.21%), so 1.00 = 100bp."""
    last = _price(symbol)
    rows = _ok(market_data.get_history(symbol, months=2))
    if last is None or not rows or len(rows) < 21:
        return None
    return (last - rows[-21]["close"]) * 100


def _breadth(symbols: list[str], min_symbols: int) -> float | None:
    if not symbols:
        return None
    above = usable = 0
    if len(symbols) == 1:
        trend = _trend(symbols[0])
        if trend is not None:
            usable = 1
            above = int(trend > 0)
    else:
        workers = min(8, len(symbols))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for trend in pool.map(_trend, symbols):
                if trend is None:
                    continue
                usable += 1
                above += trend > 0
    return above / usable if usable >= min_symbols else None


def _scale(x: float, at_0: float, at_100: float) -> float:
    return max(0.0, min(100.0, 100 * (x - at_0) / (at_100 - at_0)))


def compute_regime(watchlist_symbols: list[str], cache_key: str | None = None) -> dict:
    """Schema-A regime composite. Cached ~15 min under ``cache_key`` if given."""
    if cache_key:
        cached = market_cache.get_cached_quote(cache_key)
        if cached is not None:
            return cached

    config = load_config()
    symbols, weights, scales = config["symbols"], config["weights"], config["scales"]
    inputs = {
        "vix": lambda: _price(symbols["vix"]),
        "trend_spx": lambda: _trend(symbols["trend_spx"]),
        "trend_ixic": lambda: _trend(symbols["trend_ixic"]),
        "breadth": lambda: _breadth(
            sorted(set(watchlist_symbols)), config["breadth_min_symbols"]
        ),
        "rates_10y": lambda: _rates_change_bp(symbols["rates_10y"]),
    }

    def _eval(key: str):
        try:
            return key, inputs[key]()
        except Exception:
            logger.warning("market_internals: %s failed", key, exc_info=True)
            return key, None

    values, subs = {}, {}
    keys = list(weights)
    if len(keys) <= 1:
        pairs = [_eval(k) for k in keys]
    else:
        with ThreadPoolExecutor(max_workers=min(5, len(keys))) as pool:
            pairs = list(pool.map(_eval, keys))
    for key, val in pairs:
        values[key] = val
        if val is not None:
            subs[key] = _scale(val, *scales[key])

    live_weight = sum(weights[k] for k in subs)
    components = []
    for key in weights:
        stale = key not in subs
        share = 0 if stale else weights[key] / live_weight
        components.append(
            {
                "key": key,
                "label": LABELS.get(key, key),
                "value": None if stale else round(values[key], 4),
                "contribution": None if stale else round(share * (subs[key] - 50)),
                "stale": stale,
            }
        )

    if subs:
        score = round(sum(weights[k] * s for k, s in subs.items()) / live_weight)
        bands = config["bands"]
        regime = (
            "risk-on"
            if score >= bands["risk_on"]
            else "risk-off"
            if score <= bands["risk_off"]
            else "neutral"
        )
    else:
        score, regime = None, "neutral"

    now = datetime.now(timezone.utc).isoformat()
    result = {
        "as_of": now,
        "regime": regime,
        "score": score,
        "components": components,
        "meta": {
            "provider": "computed",
            "fetched_at": now,
            "inputs_stale": [c["key"] for c in components if c["stale"]],
        },
    }
    # ponytail: an all-stale result isn't cached, so the next call retries.
    if cache_key and subs:
        try:
            market_cache.cache_quote(cache_key, result)
        except Exception:
            logger.debug("market_internals: cache write failed", exc_info=True)
    return result


def user_breadth_symbols(db, user_id: int) -> list[str]:
    """Return sorted distinct symbols from ``user_id``'s watchlists ∪ portfolio."""
    from app.models.portfolio_position import PortfolioPosition
    from app.models.watchlist import Watchlist
    from app.models.watchlist_item import WatchlistItem

    rows = (
        db.query(WatchlistItem.symbol)
        .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
        .filter(Watchlist.user_id == user_id)
        .distinct()
        .all()
    )
    symbols = {r.symbol.upper() for r in rows if r.symbol}
    try:
        pf_rows = db.query(PortfolioPosition.symbol).distinct().all()
        symbols.update(
            r.symbol.upper()
            for r in pf_rows
            if r.symbol and "*" not in r.symbol and " " not in r.symbol
        )
    except Exception:
        pass
    return sorted(symbols)


def regime_for_user(db, user_id: int) -> dict:
    """compute_regime with breadth over ``user_id``'s watchlists ∪ portfolio."""
    return compute_regime(
        user_breadth_symbols(db, user_id), cache_key=f"__regime__:{user_id}"
    )
