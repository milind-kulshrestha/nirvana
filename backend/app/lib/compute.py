"""
Shared compute engine — pure technical-indicator math.

Two layers, one home:

- **Sequence primitives** (`sma`, `ema`, `atr`, `rsi`, `annualized_vol`,
  `pct_from`): sequence-in / float-out. Callers pass plain sequences
  (list / tuple / pandas Series) and get floats back — they never import
  pandas. This is the reusable core the per-stock metrics path consumes over
  the lowercase `daily_prices` schema.
- **ETF frame helpers** (`calculate_*`, `get_rrs_chart_data`): the yfinance
  Title-case-frame adapters + composite indicators moved as-is from
  `etf_engine`. `calculate_sma/ema/atr` delegate to the primitives; math is
  defined once.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Sequence primitives (reusable core — sequence-in / float-out)
# ---------------------------------------------------------------------------


def _series(values) -> pd.Series:
    """Coerce any sequence (list/tuple/Series) to a float Series on a fresh index."""
    return pd.Series(list(values), dtype="float64")


def sma(closes, period: int) -> float:
    return float(_series(closes).rolling(window=period).mean().iloc[-1])


def ema(closes, period: int) -> float:
    return float(_series(closes).ewm(span=period, adjust=False).mean().iloc[-1])


def atr(highs, lows, closes, period: int = 14) -> float:
    h, low, c = _series(highs), _series(lows), _series(closes)
    tr = pd.concat(
        [h - low, (h - c.shift()).abs(), (low - c.shift()).abs()], axis=1
    ).max(axis=1)
    return float(tr.ewm(alpha=1 / period, adjust=False).mean().iloc[-1])


def rsi(closes, period: int = 14) -> float:
    delta = _series(closes).diff()
    avg_gain = delta.clip(lower=0).rolling(window=period).mean()
    avg_loss = (-delta).clip(lower=0).rolling(window=period).mean()
    rs = avg_gain / avg_loss  # avg_loss==0 -> inf -> RSI 100
    return float((100 - 100 / (1 + rs)).iloc[-1])


def annualized_vol(closes, window: int | None = None) -> float:
    # Log returns: additive across periods and symmetric, the standard basis for
    # realized-vol. `window` counts returns (last `window` days), so it needs
    # window+1 closes.
    rets = np.log(_series(closes)).diff().dropna()
    if window is not None:
        rets = rets.iloc[-window:]
    return float(rets.std(ddof=1) * np.sqrt(252))


def pct_from(value: float, ref: float) -> float:
    """Percent change from `ref` to `value`, e.g. pct_from(110, 100) == 10.0."""
    return float((value / ref - 1) * 100)


# ---------------------------------------------------------------------------
# ETF frame helpers (yfinance Title-case frames — moved as-is from etf_engine)
# ---------------------------------------------------------------------------


def calculate_sma(hist_data: pd.DataFrame, period: int = 50) -> float | None:
    try:
        return sma(hist_data["Close"], period)
    except Exception:
        return None


def calculate_ema(hist_data: pd.DataFrame, period: int = 10) -> float | None:
    try:
        return ema(hist_data["Close"], period)
    except Exception:
        return None


def calculate_atr(hist_data: pd.DataFrame, period: int = 14) -> float | None:
    try:
        return atr(hist_data["High"], hist_data["Low"], hist_data["Close"], period)
    except Exception:
        return None


def calculate_abc_rating(hist_data: pd.DataFrame) -> str | None:
    try:
        ema10 = calculate_ema(hist_data, 10)
        ema20 = calculate_ema(hist_data, 20)
        sma50 = calculate_sma(hist_data, 50)
        if ema10 is None or ema20 is None or sma50 is None:
            return None
        if ema10 > ema20 and ema20 > sma50:
            return "A"
        if ema10 < ema20 and ema20 < sma50:
            return "C"
        return "B"
    except Exception:
        return None


def calculate_rrs(
    stock_data: pd.DataFrame,
    spy_data: pd.DataFrame,
    atr_length: int = 14,
    length_rolling: int = 50,
    length_sma: int = 20,
    atr_multiplier: float = 1.0,
) -> pd.DataFrame | None:
    try:
        # Normalize DatetimeIndex to date precision so microsecond differences don't prevent merging
        stock_cols = stock_data[["High", "Low", "Close"]].copy()
        spy_cols = spy_data[["High", "Low", "Close"]].copy()
        if hasattr(stock_cols.index, "normalize"):
            stock_cols.index = stock_cols.index.normalize()
        if hasattr(spy_cols.index, "normalize"):
            spy_cols.index = spy_cols.index.normalize()
        merged = pd.merge(
            stock_cols,
            spy_cols,
            left_index=True,
            right_index=True,
            suffixes=("_stock", "_spy"),
            how="inner",
        )
        if len(merged) < atr_length + 1:
            return None
        for prefix in ["stock", "spy"]:
            h, low, c = (
                merged[f"High_{prefix}"],
                merged[f"Low_{prefix}"],
                merged[f"Close_{prefix}"],
            )
            tr = pd.concat(
                [h - low, (h - c.shift()).abs(), (low - c.shift()).abs()], axis=1
            ).max(axis=1)
            merged[f"atr_{prefix}"] = tr.ewm(alpha=1 / atr_length, adjust=False).mean()
        sc = merged["Close_stock"] - merged["Close_stock"].shift(1)
        spy_c = merged["Close_spy"] - merged["Close_spy"].shift(1)
        spy_pi = spy_c / merged["atr_spy"]
        expected = spy_pi * merged["atr_stock"] * atr_multiplier
        rrs = (sc - expected) / merged["atr_stock"]
        rolling_rrs = rrs.rolling(window=length_rolling, min_periods=1).mean()
        rrs_sma = rolling_rrs.rolling(window=length_sma, min_periods=1).mean()
        return pd.DataFrame(
            {"RRS": rrs, "rollingRRS": rolling_rrs, "RRS_SMA": rrs_sma},
            index=merged.index,
        )
    except Exception:
        return None


def get_rrs_chart_data(rrs_df: pd.DataFrame | None, n: int = 20) -> list[float]:
    """Return the last n rollingRRS values as a plain float list for the sparkline."""
    if rrs_df is None or len(rrs_df) == 0:
        return []
    vals = rrs_df["rollingRRS"].tail(n).tolist()
    return [
        round(float(v), 4) if np.isfinite(v) else 0.0 for v in vals
    ]  # NaN/inf -> 0.0
