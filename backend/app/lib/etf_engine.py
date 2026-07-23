"""
ETF data engine — fetches metrics from Yahoo Finance and computes
technical indicators (ABC Rating, ATR, ATRx, VARS/RRS).
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import AsyncIterator

import pandas as pd
import yfinance as yf
from scipy.stats import rankdata

# Indicator math lives in the shared compute engine; re-exported here so the
# existing frame-based call sites (and test_etf_engine) keep their import path.
from app.lib.compute import (  # noqa: F401
    calculate_abc_rating,
    calculate_atr,
    calculate_ema,
    calculate_rrs,
    calculate_sma,
    get_rrs_chart_data,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Static data: ETF groups and leveraged ETF map
# ---------------------------------------------------------------------------

STOCK_GROUPS: dict[str, list[str]] = {
    "Indices": ["QQQE", "MGK", "QQQ", "IBIT", "RSP", "MDY", "IWM", "TLT", "SPY", "ETHA", "DIA"],
    "S&P Style": ["IJS", "IJR", "IJT", "IJJ", "IJH", "IJK", "IVE", "IVV", "IVW"],
    "Sel Sectors": ["XLK", "XLI", "XLC", "XLF", "XLU", "XLY", "XLRE", "XLP", "XLB", "XLE", "XLV"],
    "EW Sectors": ["RSPT", "RSPC", "RSPN", "RSPF", "RSP", "RSPD", "RSPU", "RSPR", "RSPH", "RSPM", "RSPS", "RSPG"],
    "Industries": [
        "TAN", "KCE", "IBUY", "QQQE", "JETS", "IBB", "SMH", "CIBR", "UTES", "ROBO", "IGV", "WCLD", "ITA", "PAVE",
        "BLOK", "AIQ", "IYZ", "PEJ", "FDN", "KBE", "UNG", "BOAT", "KWEB", "KRE", "IBIT", "XRT", "IHI", "DRIV",
        "MSOS", "SOCL", "XLU", "ARKF", "SLX", "ARKK", "XTN", "XME", "KIE", "GLD", "GXC", "SCHH", "GDX", "IPAY",
        "IWM", "XOP", "VNQ", "EATZ", "FXI", "DBA", "ICLN", "SILJ", "REZ", "LIT", "SLV", "XHB", "XHE", "PBJ",
        "USO", "DBC", "FCG", "XBI", "ARKG", "CPER", "XES", "OIH", "PPH", "FNGS", "URA", "WGMI", "REMX",
    ],
    "Countries": [
        "EZA", "ARGT", "EWA", "THD", "EIDO", "EWC", "GREK", "EWP", "EWG", "EWL", "EUFN", "EWY", "IEUR", "EFA",
        "ACWI", "IEV", "EWQ", "EWI", "EWJ", "EWW", "ECH", "EWD", "ASHR", "EWS", "KSA", "INDA", "EEM", "EWZ",
        "TUR", "EWH", "EWT", "MCHI",
    ],
}

LEVERAGED_ETFS: dict[str, dict[str, list[str]]] = {
    "QQQ":  {"long": ["TQQQ"],        "short": ["SQQQ"]},
    "MDY":  {"long": ["MIDU"],        "short": []},
    "IWM":  {"long": ["TNA"],         "short": ["TZA"]},
    "TLT":  {"long": ["TMF"],         "short": ["TMV"]},
    "SPY":  {"long": ["SPXL", "UPRO"],"short": ["SPXS", "SH"]},
    "ETHA": {"long": ["ETHU"],        "short": []},
    "XLK":  {"long": ["TECL"],        "short": ["TECS"]},
    "XLI":  {"long": ["DUSL"],        "short": []},
    "XLC":  {"long": ["LTL"],         "short": []},
    "XLF":  {"long": ["FAS"],         "short": ["FAZ"]},
    "XLU":  {"long": ["UTSL"],        "short": []},
    "XLY":  {"long": ["WANT"],        "short": ["SCC"]},
    "XLRE": {"long": ["DRN"],         "short": ["DRV"]},
    "XLP":  {"long": ["UGE"],         "short": ["SZK"]},
    "XLB":  {"long": ["UYM"],         "short": ["SMN"]},
    "XLE":  {"long": ["ERX"],         "short": ["ERY"]},
    "XLV":  {"long": ["CURE"],        "short": []},
    "SMH":  {"long": ["SOXL"],        "short": ["SOXS"]},
    "ARKK": {"long": ["TARK"],        "short": ["SARK"]},
    "XTN":  {"long": ["TPOR"],        "short": []},
    "KWEB": {"long": ["CWEB"],        "short": []},
    "XRT":  {"long": ["RETL"],        "short": []},
    "KRE":  {"long": ["DPST"],        "short": []},
    "DRIV": {"long": ["EVAV"],        "short": []},
    "XBI":  {"long": ["LABU"],        "short": ["LABD"]},
    "ROBO": {"long": ["UBOT"],        "short": []},
    "XHB":  {"long": ["NAIL"],        "short": []},
    "FNGS": {"long": ["FNGB"],        "short": ["FNGD"]},
    "WCLD": {"long": ["CLDL"],        "short": []},
    "XOP":  {"long": ["GUSH"],        "short": ["DRIP"]},
    "FDN":  {"long": ["WEBL"],        "short": ["WEBS"]},
    "FXI":  {"long": ["YINN"],        "short": ["YANG"]},
    "PEJ":  {"long": ["OOTO"],        "short": []},
    "USO":  {"long": ["UCO"],         "short": ["SCO"]},
    "PPH":  {"long": ["PILL"],        "short": []},
    "ITA":  {"long": ["DFEN"],        "short": []},
    "SLV":  {"long": ["AGQ"],         "short": ["ZSL"]},
    "GLD":  {"long": ["UGL"],         "short": ["GLL"]},
    "UNG":  {"long": ["BOIL"],        "short": ["KOLD"]},
    "GDX":  {"long": ["NUGT", "GDXU"],"short": ["JDST", "GDXD"]},
    "IBIT": {"long": ["BITX", "BITU"],"short": ["SBIT", "BITI"]},
    "MSOS": {"long": ["MSOX"],        "short": []},
    "EWY":  {"long": ["KORU"],        "short": []},
    "IEV":  {"long": ["EURL"],        "short": []},
    "EWJ":  {"long": ["EZJ"],         "short": []},
    "EWW":  {"long": ["MEXX"],        "short": []},
    "ASHR": {"long": ["CHAU"],        "short": []},
    "INDA": {"long": ["INDL"],        "short": []},
    "EEM":  {"long": ["EDC"],         "short": ["EDZ"]},
    "EWZ":  {"long": ["BRZU"],        "short": []},
}


# ---------------------------------------------------------------------------
# yfinance fetch functions (synchronous — call via asyncio.to_thread)
# ---------------------------------------------------------------------------

def _get_leveraged(ticker: str) -> tuple[list[str], list[str]]:
    entry = LEVERAGED_ETFS.get(ticker.upper(), {})
    return entry.get("long", []), entry.get("short", [])


def fetch_etf_row(symbol: str, group_name: str) -> dict | None:
    """
    Fetch all metrics for one ETF symbol via yfinance.
    Returns a flat dict ready for save_etf_snapshot(), or None on failure.
    Synchronous — call via asyncio.to_thread() from async contexts.
    """
    try:
        stock = yf.Ticker(symbol)
        hist_21  = stock.history(period="21d")
        hist_60  = stock.history(period="60d")
        if len(hist_21) < 2 or len(hist_60) < 50:
            return None

        daily = float((hist_21["Close"].iloc[-1] / hist_21["Close"].iloc[-2] - 1) * 100)
        intra = float((hist_21["Close"].iloc[-1] / hist_21["Open"].iloc[-1] - 1) * 100)
        d5    = float((hist_21["Close"].iloc[-1] / hist_21["Close"].iloc[-6] - 1) * 100) if len(hist_21) >= 6 else None
        d20   = float((hist_21["Close"].iloc[-1] / hist_21["Close"].iloc[-21] - 1) * 100) if len(hist_21) >= 21 else None

        sma50   = calculate_sma(hist_60)
        atr     = calculate_atr(hist_60)
        current = float(hist_60["Close"].iloc[-1])
        atr_pct = round((atr / current) * 100, 1) if (atr and current) else None
        dist    = round(100 * (current / sma50 - 1) / atr_pct, 2) if (sma50 and atr_pct and atr_pct != 0) else None
        abc     = calculate_abc_rating(hist_60)

        # Fetch ETF name from info
        name = None
        try:
            info = stock.info or {}
            name = info.get("longName") or info.get("shortName")
        except Exception:
            pass

        rrs_df  = None
        rs_sts  = None
        try:
            end   = datetime.now()
            start = end - timedelta(days=120)
            hist_120 = stock.history(start=start, end=end)
            spy_120  = yf.Ticker("SPY").history(start=start, end=end)
            if len(hist_120) >= 21 and len(spy_120) >= 21:
                rrs_df = calculate_rrs(hist_120, spy_120)
                if rrs_df is not None and len(rrs_df) >= 21:
                    recent = rrs_df["rollingRRS"].iloc[-21:]
                    ranks  = rankdata(recent, method="average")
                    rs_sts = round(float((ranks[-1] - 1) / (len(recent) - 1) * 100), 0)
        except Exception as e:
            logger.debug("RRS error %s: %s", symbol, e)

        long_etfs, short_etfs = _get_leveraged(symbol)

        return {
            "symbol":         symbol.upper(),
            "name":           name,
            "group_name":     group_name,
            "daily":          round(daily, 2),
            "intra":          round(intra, 2),
            "d5":             round(d5, 2) if d5 is not None else None,
            "d20":            round(d20, 2) if d20 is not None else None,
            "atr_pct":        atr_pct,
            "dist_sma50_atr": dist,
            "rs":             rs_sts,
            "abc":            abc,
            "long_etfs":      long_etfs,
            "short_etfs":     short_etfs,
            "rrs_chart":      get_rrs_chart_data(rrs_df),
        }
    except Exception as e:
        logger.warning("Error fetching %s: %s", symbol, e, exc_info=True)
        return None


def fetch_etf_holdings_sync(symbol: str) -> list[dict]:
    """Fetch top 10 holdings for an ETF via yfinance. Returns [] on failure."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.funds_data.top_holdings
        if df is not None and len(df) > 0:
            holdings = []
            for idx, row in df.head(10).iterrows():
                holding_symbol = str(row.get("Symbol", "")) if pd.isna(idx) else str(idx).strip()
                if not holding_symbol or holding_symbol == "nan":
                    continue
                weight = row.get("Holding Percent", row.get("weight"))
                try:
                    weight = float(weight) if weight is not None else None
                except (ValueError, TypeError):
                    weight = None
                holdings.append({"symbol": holding_symbol, "weight": weight})
            return holdings
    except Exception as e:
        logger.debug("Holdings error %s: %s", symbol, e)
    return []


# ---------------------------------------------------------------------------
# Async orchestration (used by the SSE refresh endpoint)
# ---------------------------------------------------------------------------

async def stream_etf_refresh(
    custom_symbols: list[str],
) -> AsyncIterator[dict]:
    """
    Async generator that fetches all preset + custom ETFs and yields progress events.

    Yields dicts:
      { "type": "progress", "symbol": "SPY", "done": 12, "total": 180 }
      { "type": "error",    "symbol": "XYZ", "msg": "no data", "done": 12, "total": 180 }
      { "type": "complete", "built_at": "..." }
    """
    from app.lib.market_cache import save_etf_snapshot

    # Build ordered work list: preset groups + Custom group
    work: list[tuple[str, str]] = []
    preset_symbols = set()
    for group_name, symbols in STOCK_GROUPS.items():
        for sym in symbols:
            work.append((sym, group_name))
            preset_symbols.add(sym.upper())
    for sym in custom_symbols:
        if sym.upper() not in preset_symbols:
            work.append((sym.upper(), "Custom"))

    total = len(work)
    rows: list[dict] = []

    for done, (symbol, group_name) in enumerate(work, start=1):
        row = await asyncio.to_thread(fetch_etf_row, symbol, group_name)
        if row:
            rows.append(row)
            yield {"type": "progress", "symbol": symbol, "done": done, "total": total}
        else:
            yield {"type": "error", "symbol": symbol, "msg": "no data", "done": done, "total": total}

    built_at = datetime.now(timezone.utc)
    save_etf_snapshot(rows, built_at)
    yield {"type": "complete", "built_at": built_at.isoformat()}
