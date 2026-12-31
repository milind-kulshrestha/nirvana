"""Market data orchestrator — single entry point for routes, agent tools, and scheduler.

Every public function returns a wrapped envelope (``{"data": ..., "meta": ...}``).
On total provider failure the envelope is a failure envelope with ``data=None``
and ``meta.error`` / ``meta.error_class`` set; callers (routes, agents) inspect
the envelope and decide how to surface the error.

Envelope wrapping is the *single point of truth* — providers return raw shapes;
this module wraps once. Callers must never call ``wrap_market_result`` themselves.
"""

from __future__ import annotations

import logging
import time

import httpx
from datetime import datetime, timezone
from typing import Any, Callable

from app.lib.agent.market_envelope import wrap_market_result
from app.lib import calendar_service
from app.lib import market_cache
from app.lib.providers.base import (
    ProviderError,
    ProviderTimeoutError,
    SymbolNotFoundError,
)
from app.lib.providers.registry import get_registry

logger = logging.getLogger(__name__)

# TTLs (seconds) — also used by envelope.is_stale computation.
_TTL_QUOTE = 15 * 60  # 15 min
_TTL_HISTORY = 60 * 60  # 1 h (history is series; TTL only used for envelope)
_TTL_OHLCV = 60 * 60  # 1 h
_TTL_MA200 = 24 * 60 * 60  # 24 h
_TTL_PERFORMANCE = 15 * 60  # 15 min
_TTL_TECHNICALS = 15 * 60  # 15 min
_TTL_FUNDAMENTALS = 24 * 60 * 60
_TTL_EARNINGS = 24 * 60 * 60
_TTL_INSIDER = 24 * 60 * 60


def _ttl(op: str, fallback: int) -> int:
    try:
        from app.lib.files.config_files import get_cache_ttl

        return get_cache_ttl(op, fallback)
    except Exception:
        return fallback


# ---------------------------------------------------------------------------
# Chain-walk helper
# ---------------------------------------------------------------------------


def _walk_chain(
    op: str,
    symbol: str,
    call: Callable[[Any], Any],
) -> tuple[Any, str]:
    """Walk the provider chain for ``op`` and return ``(data, provider_name)``.

    Each attempt is logged with structured fields. On total exhaustion, raises
    ``ProviderError`` carrying the last provider's error message.

    The ``call`` callable receives a provider instance and returns the raw result.
    """
    registry = get_registry()
    chain = registry.chain(op)
    if not chain:
        raise ProviderError(f"No providers configured for op {op!r}")

    last_exc: Exception | None = None
    for provider in chain:
        provider_name = getattr(provider, "name", type(provider).__name__)
        started = time.monotonic()
        try:
            data = call(provider)
        except (ProviderError, ProviderTimeoutError) as exc:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            logger.info(
                "provider_attempt",
                extra={
                    "provider": provider_name,
                    "op": op,
                    "symbol": symbol,
                    "reason": type(exc).__name__,
                    "error": str(exc),
                    "latency_ms": elapsed_ms,
                    "outcome": "error",
                },
            )
            last_exc = exc
            continue
        elapsed_ms = int((time.monotonic() - started) * 1000)

        # Treat empty results as a fallback signal.
        is_empty = data is None or (hasattr(data, "__len__") and len(data) == 0)
        if is_empty and op != "ma_200":
            logger.info(
                "provider_attempt",
                extra={
                    "provider": provider_name,
                    "op": op,
                    "symbol": symbol,
                    "reason": "empty",
                    "latency_ms": elapsed_ms,
                    "outcome": "empty",
                },
            )
            last_exc = SymbolNotFoundError(
                f"{provider_name} returned empty result for {symbol}"
            )
            continue

        logger.info(
            "provider_attempt",
            extra={
                "provider": provider_name,
                "op": op,
                "symbol": symbol,
                "latency_ms": elapsed_ms,
                "outcome": "ok",
            },
        )
        return data, provider_name

    if last_exc is not None:
        raise last_exc
    raise ProviderError(f"All providers exhausted for op={op} symbol={symbol}")


def _failure_envelope(symbol: str, exc: Exception) -> dict:
    """Build a failure envelope from a caught provider exception."""
    return wrap_market_result(
        data=None,
        symbol=symbol,
        source="unavailable",
        ttl_seconds=0,
        error=str(exc),
        error_class=type(exc).__name__,
    )


# ---------------------------------------------------------------------------
# Public API — one function per Protocol method
# ---------------------------------------------------------------------------


def get_quote(symbol: str) -> dict:
    """Return a quote envelope for ``symbol``."""
    sym = symbol.upper()

    # Cache hit?
    ttl = _ttl("quote", _TTL_QUOTE)
    cached = market_cache.get_cached_quote(sym)
    if cached is not None:
        fetched_at = market_cache.get_quote_fetched_at(sym) or datetime.now(
            timezone.utc
        )
        return wrap_market_result(
            data=cached,
            symbol=sym,
            source="cache",
            ttl_seconds=ttl,
            fetched_at=fetched_at,
        )

    try:
        data, provider_name = _walk_chain("quote", sym, lambda p: p.get_quote(sym))
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    try:
        market_cache.cache_quote(sym, data)
    except Exception:
        logger.debug("Cache write failed for quote %s", sym, exc_info=True)

    return wrap_market_result(
        data=data, symbol=sym, source=provider_name, ttl_seconds=ttl
    )


def _resample(rows: list[dict], interval: str) -> list[dict]:
    """Downsample daily close rows to the last row per week ("1wk") or month
    ("1mo"). Rows must be date-ordered; "1d" returns them unchanged."""
    if interval == "1d":
        return rows

    def bucket(d: str):
        dt = datetime.strptime(d, "%Y-%m-%d")
        return dt.isocalendar()[:2] if interval == "1wk" else (dt.year, dt.month)

    last: dict = {}
    for row in rows:
        last[bucket(row["date"])] = row
    return list(last.values())


def get_history(
    symbol: str, months: int = 6, interval: str = "1d", adjusted: bool = False
) -> dict:
    """Return a history envelope (close-only series) for ``symbol``.

    ``interval`` ("1d"/"1wk"/"1mo") downsamples daily closes; ``adjusted``
    returns dividend/split-adjusted closes (total return) and bypasses the
    daily_prices cache, which only holds unadjusted closes (#313).
    """
    sym = symbol.upper()
    if adjusted or interval != "1d":
        return _get_history_long(sym, months, interval, adjusted)

    # Cache hit? — daily_prices has no per-symbol fetched_at; treat cache-fresh
    # rows as "now" (envelope is_stale only fires if no row covers the range).
    from datetime import timedelta

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=months * 31)
    cached_rows = market_cache.get_cached_history(
        sym, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")
    )
    if cached_rows and len(cached_rows) >= months * 15:
        rows = [{"date": r["date"], "close": float(r["close"])} for r in cached_rows]
        return wrap_market_result(
            data=rows,
            symbol=sym,
            source="cache",
            ttl_seconds=_TTL_HISTORY,
        )

    try:
        data, provider_name = _walk_chain(
            "history", sym, lambda p: p.get_history(sym, months)
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    # Cache rows individually (daily_prices schema is granular).
    try:
        market_cache.cache_history(
            sym,
            [
                {
                    "date": row["date"],
                    "open": None,
                    "high": None,
                    "low": None,
                    "close": row["close"],
                    "volume": None,
                }
                for row in data
            ],
        )
    except Exception:
        logger.debug("Cache write failed for history %s", sym, exc_info=True)

    return wrap_market_result(
        data=data, symbol=sym, source=provider_name, ttl_seconds=_TTL_HISTORY
    )


def _get_history_long(sym: str, months: int, interval: str, adjusted: bool) -> dict:
    try:
        data, provider_name = _walk_chain(
            "history", sym, lambda p: p.get_history(sym, months, adjusted=adjusted)
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    if not adjusted:
        try:
            market_cache.cache_history(
                sym,
                [{"date": r["date"], "close": r["close"]} for r in data],
            )
        except Exception:
            logger.debug("Cache write failed for history %s", sym, exc_info=True)

    return wrap_market_result(
        data=_resample(data, interval),
        symbol=sym,
        source=provider_name,
        ttl_seconds=_TTL_HISTORY,
    )


# ---------------------------------------------------------------------------
# FRED macro series (#313)
# ---------------------------------------------------------------------------

_FRED_BASE = "https://api.stlouisfed.org/fred"
_TTL_FRED = 12 * 60 * 60
_FRED_TIMEOUT_S = 15


def _fred_api_key() -> str:
    from app.config import settings

    return settings.FRED_API_KEY


def _fred_missing_key(series: str) -> dict:
    return wrap_market_result(
        data=None,
        symbol=series,
        source="unavailable",
        ttl_seconds=0,
        error=(
            "FRED API key not configured. Add a free key (fred.stlouisfed.org) "
            "in Settings -> API Keys, or set fred_api_key in ~/.nirvana/config.json."
        ),
        error_class="MissingApiKey",
    )


def _fred_get(path: str, params: dict) -> dict:
    resp = httpx.get(
        f"{_FRED_BASE}/{path}",
        params={**params, "api_key": _fred_api_key(), "file_type": "json"},
        timeout=_FRED_TIMEOUT_S,
    )
    resp.raise_for_status()
    return resp.json()


def get_fred_series(
    series_id: str,
    start: str | None = None,
    end: str | None = None,
    frequency: str | None = None,
) -> dict:
    """Return a FRED observations envelope: ``{series_id, observations:[{date, value}]}``.

    Observations are upserted into the DuckDB ``fred_observations`` table so the
    agent can join them with ``daily_prices`` via ``stocks sql``.
    """
    from app.lib.files.config_files import is_data_source_enabled

    sid = series_id.upper()
    if not is_data_source_enabled("fred"):
        return wrap_market_result(
            data=None,
            symbol=sid,
            source="unavailable",
            ttl_seconds=0,
            error="FRED data source is disabled in financial-data.json.",
            error_class="ProviderDisabled",
        )
    if not _fred_api_key():
        return _fred_missing_key(sid)

    params = {"series_id": sid}
    if start:
        params["observation_start"] = start
    if end:
        params["observation_end"] = end
    if frequency:
        params["frequency"] = frequency
    try:
        payload = _fred_get("series/observations", params)
    except Exception as exc:
        return _failure_envelope(sid, exc)

    observations = [
        {"date": o["date"], "value": float(o["value"])}
        for o in payload.get("observations", [])
        if o.get("value") not in (None, "", ".")  # "." = missing in FRED
    ]
    try:
        market_cache.cache_fred_observations(sid, observations)
    except Exception:
        logger.debug("Cache write failed for FRED %s", sid, exc_info=True)

    return wrap_market_result(
        data={"series_id": sid, "observations": observations},
        symbol=sid,
        source="fred",
        ttl_seconds=_TTL_FRED,
    )


def search_fred(query: str, limit: int = 10) -> dict:
    """Search FRED series by text; returns id/title/frequency/units/span."""
    from app.lib.files.config_files import is_data_source_enabled

    if not is_data_source_enabled("fred"):
        return wrap_market_result(
            data=None,
            symbol=query,
            source="unavailable",
            ttl_seconds=0,
            error="FRED data source is disabled in financial-data.json.",
            error_class="ProviderDisabled",
        )
    if not _fred_api_key():
        return _fred_missing_key(query)
    try:
        payload = _fred_get(
            "series/search",
            {"search_text": query, "limit": limit, "order_by": "popularity"},
        )
    except Exception as exc:
        return _failure_envelope(query, exc)

    data = [
        {
            "id": s["id"],
            "title": s.get("title"),
            "frequency": s.get("frequency_short"),
            "units": s.get("units_short"),
            "observation_start": s.get("observation_start"),
            "observation_end": s.get("observation_end"),
        }
        for s in payload.get("seriess", [])
    ]
    return wrap_market_result(
        data=data, symbol=query, source="fred", ttl_seconds=_TTL_FRED
    )


def get_ohlcv(symbol: str, days: int = 365) -> dict:
    """Return an OHLCV envelope for ``symbol``."""
    from datetime import timedelta

    sym = symbol.upper()
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    cached_rows = market_cache.get_cached_history(
        sym, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")
    )
    if cached_rows and len(cached_rows) >= days * 0.6:
        return wrap_market_result(
            data=cached_rows,
            symbol=sym,
            source="cache",
            ttl_seconds=_TTL_OHLCV,
        )

    try:
        data, provider_name = _walk_chain(
            "ohlcv", sym, lambda p: p.get_ohlcv(sym, days)
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    try:
        market_cache.cache_history(sym, data)
    except Exception:
        logger.debug("Cache write failed for ohlcv %s", sym, exc_info=True)

    return wrap_market_result(
        data=data, symbol=sym, source=provider_name, ttl_seconds=_TTL_OHLCV
    )


def get_ma_200(symbol: str) -> dict:
    """Return an MA-200 envelope (data is float | None) for ``symbol``."""
    sym = symbol.upper()

    # Try computing from cached daily_prices (>=200 rows).
    from datetime import timedelta

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=365)
    cached_rows = market_cache.get_cached_history(
        sym, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")
    )
    if cached_rows and len(cached_rows) >= 200:
        closes = [
            float(r["close"]) for r in cached_rows[-200:] if r.get("close") is not None
        ]
        if len(closes) == 200:
            ma = round(sum(closes) / 200, 2)
            return wrap_market_result(
                data=ma,
                symbol=sym,
                source="cache",
                ttl_seconds=_TTL_MA200,
            )

    try:
        data, provider_name = _walk_chain("ma_200", sym, lambda p: p.get_ma_200(sym))
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    return wrap_market_result(
        data=data, symbol=sym, source=provider_name, ttl_seconds=_TTL_MA200
    )


def get_performance(symbol: str) -> dict:
    """Return a performance envelope (multi-period returns) for ``symbol``."""
    sym = symbol.upper()
    cache_key = f"{sym}:performance"

    cached = market_cache.get_cached_quote(cache_key)
    if cached is not None:
        fetched_at = market_cache.get_quote_fetched_at(cache_key) or datetime.now(
            timezone.utc
        )
        return wrap_market_result(
            data=cached,
            symbol=sym,
            source="cache",
            ttl_seconds=_TTL_PERFORMANCE,
            fetched_at=fetched_at,
        )

    try:
        data, provider_name = _walk_chain(
            "performance", sym, lambda p: p.get_performance(sym)
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    try:
        market_cache.cache_quote(cache_key, data)
    except Exception:
        logger.debug("Cache write failed for performance %s", sym, exc_info=True)

    return wrap_market_result(
        data=data, symbol=sym, source=provider_name, ttl_seconds=_TTL_PERFORMANCE
    )


def _compute_technicals(rows: list[dict]) -> dict | None:
    """Derive the technicals block from daily OHLCV rows via ``compute.*``.

    ATR needs high/low, which close-only cache writers leave ``NULL`` — so it is
    computed only over rows that carry a full OHLC bar. The rest key off close.
    """
    from app.lib import compute

    closes = [float(r["close"]) for r in rows if r.get("close") is not None]
    if not closes:
        return None
    last = closes[-1]

    ohlc = [
        r
        for r in rows
        if r.get("high") is not None
        and r.get("low") is not None
        and r.get("close") is not None
    ]
    atr_pct = None
    if len(ohlc) >= 15 and last:
        atr_val = compute.atr(
            [float(r["high"]) for r in ohlc],
            [float(r["low"]) for r in ohlc],
            [float(r["close"]) for r in ohlc],
            14,
        )
        atr_pct = atr_val / last * 100

    return {
        "vol_30d": compute.annualized_vol(closes, window=30)
        if len(closes) >= 31
        else None,
        "rsi_14": compute.rsi(closes, 14) if len(closes) >= 15 else None,
        "atr_pct": atr_pct,
        "dist_ma200": compute.pct_from(last, compute.sma(closes, 200))
        if len(closes) >= 200
        else None,
        "high_52w_pct": compute.pct_from(last, max(closes[-252:])),
    }


def get_technicals(symbol: str) -> dict:
    """Return a technicals envelope (vol_30d, rsi_14, atr_pct, dist_ma200,
    high_52w_pct) for ``symbol``, computed from cached daily OHLCV.

    JSON-cached under ``{SYM}:technicals`` w/ TTL (mirrors ``get_performance``).
    On thin/empty ``daily_prices`` the OHLCV chain warms on demand via
    ``get_ohlcv`` — mirroring ``get_ma_200``'s provider fallback, no scheduler change.
    """
    sym = symbol.upper()
    cache_key = f"{sym}:technicals"

    cached = market_cache.get_cached_quote(cache_key)
    if cached is not None:
        fetched_at = market_cache.get_quote_fetched_at(cache_key) or datetime.now(
            timezone.utc
        )
        return wrap_market_result(
            data=cached,
            symbol=sym,
            source="cache",
            ttl_seconds=_TTL_TECHNICALS,
            fetched_at=fetched_at,
        )

    # get_ohlcv reads cached daily_prices, warms the chain on thin cache, and
    # persists full OHLC — exactly the read-then-warm contract technicals need.
    ohlcv_env = get_ohlcv(sym)
    rows = ohlcv_env["data"]
    if not rows:
        return _failure_envelope(
            sym, ProviderError(ohlcv_env["meta"].get("error") or "No price data")
        )

    data = _compute_technicals(rows)
    if data is None:
        return _failure_envelope(sym, ProviderError("No closes to compute technicals"))

    try:
        market_cache.cache_quote(cache_key, data)
    except Exception:
        logger.debug("Cache write failed for technicals %s", sym, exc_info=True)

    return wrap_market_result(
        data=data,
        symbol=sym,
        source=ohlcv_env["meta"].get("source", "cache"),
        ttl_seconds=_TTL_TECHNICALS,
    )


def _next_filing_expiry(symbol: str) -> datetime | None:
    """Next expected quarterly filing (≈ next earnings) as a tz-aware instant.

    Fundamentals are fresh until the next filing, not for a fixed 24h. Sourced
    from the earnings calendar; returns None when unknown so callers fall back
    to the ttl. Never fetches a new provider path beyond the calendar chain.
    """
    result = calendar_service._earnings_date_for(symbol)
    if not result or not result.get("date"):
        return None
    try:
        return datetime.strptime(result["date"], "%Y-%m-%d").replace(
            tzinfo=timezone.utc
        )
    except (ValueError, TypeError):
        return None


def get_fundamentals(symbol: str) -> dict:
    """Return a fundamentals envelope for ``symbol``."""
    sym = symbol.upper()
    cache_key = f"{sym}:fundamentals"
    expires_at = _next_filing_expiry(sym)

    cached = market_cache.get_cached_fundamentals(cache_key)
    if cached is not None:
        fetched_at = market_cache.get_fundamentals_fetched_at(
            cache_key
        ) or datetime.now(timezone.utc)
        return wrap_market_result(
            data=cached,
            symbol=sym,
            source="cache",
            ttl_seconds=_TTL_FUNDAMENTALS,
            fetched_at=fetched_at,
            expires_at=expires_at,
        )

    try:
        data, provider_name = _walk_chain(
            "fundamentals", sym, lambda p: p.get_fundamentals(sym)
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    try:
        market_cache.cache_fundamentals(cache_key, data)
    except Exception:
        logger.debug("Cache write failed for fundamentals %s", sym, exc_info=True)

    return wrap_market_result(
        data=data,
        symbol=sym,
        source=provider_name,
        ttl_seconds=_TTL_FUNDAMENTALS,
        expires_at=expires_at,
    )


def get_earnings(symbol: str) -> dict:
    """Return an earnings envelope for ``symbol``."""
    sym = symbol.upper()
    cache_key = f"{sym}:earnings"

    cached = market_cache.get_cached_fundamentals(cache_key)
    if cached is not None:
        fetched_at = market_cache.get_fundamentals_fetched_at(
            cache_key
        ) or datetime.now(timezone.utc)
        return wrap_market_result(
            data=cached,
            symbol=sym,
            source="cache",
            ttl_seconds=_TTL_EARNINGS,
            fetched_at=fetched_at,
        )

    try:
        data, provider_name = _walk_chain(
            "earnings", sym, lambda p: p.get_earnings(sym)
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)

    try:
        market_cache.cache_fundamentals(cache_key, data)
    except Exception:
        logger.debug("Cache write failed for earnings %s", sym, exc_info=True)

    return wrap_market_result(
        data=data, symbol=sym, source=provider_name, ttl_seconds=_TTL_EARNINGS
    )


def get_insider_trading(symbol: str) -> dict:
    """Return an insider-trading envelope (Form 4 transactions) for ``symbol``."""
    sym = symbol.upper()
    cache_key = f"{sym}:insider_trades"

    cached = market_cache.get_cached_fundamentals(cache_key)
    if cached is not None:
        fetched_at = market_cache.get_fundamentals_fetched_at(
            cache_key
        ) or datetime.now(timezone.utc)
        return wrap_market_result(
            data=cached,
            symbol=sym,
            source="cache",
            ttl_seconds=_TTL_INSIDER,
            fetched_at=fetched_at,
        )

    try:
        data, provider_name = _walk_chain(
            "insider_trading", sym, lambda p: p.get_insider_trading(sym)
        )
    except ProviderError as exc:
        # Insider trades are best-effort historically: empty list is preferable
        # to a hard error for the existing route handler shape. Surface as
        # a "successful but empty" envelope when error_class is SymbolNotFoundError.
        if isinstance(exc, SymbolNotFoundError):
            return wrap_market_result(
                data=[],
                symbol=sym,
                source="sec_edgar",
                ttl_seconds=_TTL_INSIDER,
            )
        return _failure_envelope(sym, exc)

    try:
        market_cache.cache_fundamentals(cache_key, data)
    except Exception:
        logger.debug("Cache write failed for insider trades %s", sym, exc_info=True)

    return wrap_market_result(
        data=data, symbol=sym, source=provider_name, ttl_seconds=_TTL_INSIDER
    )


def get_sec_filings(
    symbol: str,
    forms: list[str] | None = None,
    limit: int = 10,
) -> dict:
    """Return an SEC filings index envelope for ``symbol``."""
    from app.lib.providers.sec_edgar import SECEdgarProvider

    sym = symbol.upper()
    provider = SECEdgarProvider()
    try:
        filings = provider.list_filings(sym, forms=forms, limit=limit)
    except ProviderError as exc:
        return _failure_envelope(sym, exc)
    return wrap_market_result(
        data={"symbol": sym, "filings": filings, "count": len(filings)},
        symbol=sym,
        source="sec_edgar",
        ttl_seconds=_TTL_INSIDER,
    )


def get_sec_xbrl_facts(
    symbol: str,
    metrics: list[str] | None = None,
    years: int = 5,
    period: str = "both",
) -> dict:
    """Return an SEC XBRL standardized financial facts envelope for ``symbol``."""
    from app.lib.providers.sec_edgar import SECEdgarProvider

    sym = symbol.upper()
    provider = SECEdgarProvider()
    try:
        facts = provider.get_company_facts(
            sym, metrics=metrics, years=years, period=period
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)
    return wrap_market_result(
        data=facts,
        symbol=sym,
        source="sec_edgar",
        ttl_seconds=_TTL_FUNDAMENTALS,
    )


def read_sec_filing(
    symbol: str,
    accession_number: str | None = None,
    form: str = "10-K",
    section: str | None = None,
    max_chars: int = 40_000,
) -> dict:
    """Return an SEC filing text/section envelope for ``symbol``."""
    from app.lib.providers.sec_edgar import SECEdgarProvider

    sym = symbol.upper()
    provider = SECEdgarProvider()
    try:
        doc = provider.read_filing(
            sym,
            accession_number=accession_number,
            form=form,
            section=section,
            max_chars=max_chars,
        )
    except ProviderError as exc:
        return _failure_envelope(sym, exc)
    return wrap_market_result(
        data=doc,
        symbol=sym,
        source="sec_edgar",
        ttl_seconds=_TTL_FUNDAMENTALS,
    )


__all__ = [
    "get_quote",
    "get_history",
    "get_ohlcv",
    "get_ma_200",
    "get_performance",
    "get_fundamentals",
    "get_earnings",
    "get_insider_trading",
    "get_sec_filings",
    "get_sec_xbrl_facts",
    "read_sec_filing",
]
