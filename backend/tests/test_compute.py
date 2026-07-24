"""Exact-value tests for the shared compute engine (app/lib/compute.py).

The ETF tests (test_etf_engine.py) are shape/sign-only — they assert `atr > 0`,
not the number. These pin the exact math on fixed series so a regression in the
rolling/ewm formulas can't slip through.
"""

import pandas as pd
import pytest

from app.lib import compute


def test_sma_exact():
    # mean of the last 3 of [1,2,3,4,5] = (3+4+5)/3
    assert compute.sma([1, 2, 3, 4, 5], 3) == pytest.approx(4.0)


def test_ema_exact():
    # span=3 -> alpha=0.5, adjust=False; recursion over [1..5] settles at 4.0625
    assert compute.ema([1, 2, 3, 4, 5], 3) == pytest.approx(4.0625)


def test_atr_exact():
    # Wilder ewm(alpha=1/3) over the true-range series -> 1.7345679
    highs = [10.5, 11.5, 12.5, 11.5, 13.5]
    lows = [9.5, 10.5, 11.5, 10.5, 12.5]
    closes = [10, 11, 12, 11, 13]
    assert compute.atr(highs, lows, closes, 3) == pytest.approx(1.7345679, rel=1e-6)


def test_rsi_exact():
    # period=2 rolling-mean RSI over [1,2,3,2,4]: RS = 1.0/0.5 = 2 -> 66.6667
    assert compute.rsi([1, 2, 3, 2, 4], 2) == pytest.approx(66.6666667, rel=1e-6)


def test_rsi_all_gains_is_100():
    # strictly increasing -> avg_loss=0 -> RS=inf -> RSI pinned at 100
    assert compute.rsi([1, 2, 3, 4, 5], 2) == pytest.approx(100.0)


def test_pct_from_exact():
    assert compute.pct_from(110, 100) == pytest.approx(10.0)
    assert compute.pct_from(90, 100) == pytest.approx(-10.0)


def test_annualized_vol_log_returns_exact():
    # annualized stdev of daily LOG returns of [100,101,100,102,101]:
    # log-rets = [ln(101/100), ln(100/101), ln(102/100), ln(101/102)],
    # std(ddof=1) * sqrt(252) == 0.2358985501769339 (pins the log-return formula,
    # so a regression back to pct_change can't slip through).
    v = compute.annualized_vol([100, 101, 100, 102, 101])
    assert v == pytest.approx(0.2358985501769339, rel=1e-9)


def test_frame_adapter_delegates_to_sequence():
    # calculate_sma (frame-in, for the ETF path) must equal sma (sequence-in)
    frame = pd.DataFrame({"Close": [1, 2, 3, 4, 5]})
    assert compute.calculate_sma(frame, 3) == pytest.approx(
        compute.sma([1, 2, 3, 4, 5], 3)
    )
