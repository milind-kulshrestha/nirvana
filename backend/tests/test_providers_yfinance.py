"""YFinanceProvider — Quote/History/Fundamentals protocol conformance with mocked yfinance."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from app.lib.providers.base import (
    FundamentalsProvider,
    HistoryProvider,
    ProviderError,
    QuoteProvider,
    SymbolNotFoundError,
)
from app.lib.providers.yfinance import YFinanceProvider


@pytest.fixture
def provider():
    return YFinanceProvider(timeout_s=5.0)


def _make_fast_info(**fields):
    """Build a fast_info mock that ONLY exposes the keys you set.

    Uses spec= so any unconfigured attribute access raises AttributeError —
    matching how the provider's `_fast_info_attr` helper falls through.
    """
    fi = MagicMock(spec=list(fields.keys()))
    for name, value in fields.items():
        setattr(fi, name, value)
    return fi


def _make_history_df(closes: list[float], start: str = "2026-01-01") -> pd.DataFrame:
    idx = pd.date_range(start=start, periods=len(closes), freq="D")
    return pd.DataFrame(
        {
            "Open": closes,
            "High": [c * 1.01 for c in closes],
            "Low": [c * 0.99 for c in closes],
            "Close": closes,
            "Volume": [1_000_000] * len(closes),
        },
        index=idx,
    )


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------

class TestProtocolConformance:
    def test_implements_quote_protocol(self, provider):
        assert isinstance(provider, QuoteProvider)

    def test_implements_history_protocol(self, provider):
        assert isinstance(provider, HistoryProvider)

    def test_implements_fundamentals_protocol(self, provider):
        assert isinstance(provider, FundamentalsProvider)


# ---------------------------------------------------------------------------
# get_quote
# ---------------------------------------------------------------------------

class TestGetQuote:
    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_returns_expected_shape(self, mock_ticker, provider):
        mock_ticker.return_value.fast_info = _make_fast_info(
            lastPrice=150.0, previousClose=148.0, lastVolume=1_500_000,
        )
        quote = provider.get_quote("AAPL")
        assert set(quote.keys()) == {"price", "change", "change_percent", "volume"}
        assert quote["price"] == 150.0
        assert quote["change"] == pytest.approx(2.0)
        assert quote["change_percent"] == pytest.approx(2.0 / 148.0 * 100, abs=1e-3)
        assert quote["volume"] == 1_500_000

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_missing_symbol_raises_symbol_not_found(self, mock_ticker, provider):
        # fast_info with no lastPrice → SymbolNotFoundError.
        fi = MagicMock()
        # Make every attr access return None
        fi.lastPrice = None
        fi.last_price = None
        mock_ticker.return_value.fast_info = fi
        with pytest.raises(SymbolNotFoundError):
            provider.get_quote("BAD")

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_zero_previous_close_does_not_divide_by_zero(self, mock_ticker, provider):
        mock_ticker.return_value.fast_info = _make_fast_info(
            lastPrice=10.0, previousClose=0, lastVolume=0,
        )
        quote = provider.get_quote("EDGE")
        assert quote["change"] == 0.0
        assert quote["change_percent"] == 0.0


# ---------------------------------------------------------------------------
# get_history / get_ohlcv / get_ma_200 / get_performance
# ---------------------------------------------------------------------------

class TestHistoryFamily:
    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_get_history_returns_close_only_rows(self, mock_ticker, provider):
        mock_ticker.return_value.history.return_value = _make_history_df([100.0, 101.0, 102.5])
        rows = provider.get_history("AAPL", months=1)
        assert len(rows) == 3
        assert {"date", "close"} == set(rows[0].keys())
        assert rows[-1]["close"] == 102.5

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_get_ohlcv_returns_full_rows(self, mock_ticker, provider):
        mock_ticker.return_value.history.return_value = _make_history_df([100.0, 101.0])
        rows = provider.get_ohlcv("AAPL", days=10)
        assert {"date", "open", "high", "low", "close", "volume"}.issubset(rows[0].keys())

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_empty_history_raises_symbol_not_found(self, mock_ticker, provider):
        mock_ticker.return_value.history.return_value = pd.DataFrame()
        with pytest.raises(SymbolNotFoundError):
            provider.get_history("BAD")

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_ma_200_uses_fast_info_when_available(self, mock_ticker, provider):
        mock_ticker.return_value.fast_info = _make_fast_info(twoHundredDayAverage=247.07)
        assert provider.get_ma_200("AAPL") == 247.07

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_ma_200_falls_back_to_history_when_fast_info_missing(self, mock_ticker, provider):
        mock_ticker.return_value.fast_info = _make_fast_info(twoHundredDayAverage=None)
        # Fallback to history with 200 closes of 100 each.
        mock_ticker.return_value.history.return_value = _make_history_df([100.0] * 200)
        assert provider.get_ma_200("AAPL") == 100.0

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_performance_returns_all_period_keys(self, mock_ticker, provider):
        # 252+ days of monotonically increasing closes for a clean 1y return.
        closes = [100.0 + i * 0.1 for i in range(260)]
        mock_ticker.return_value.history.return_value = _make_history_df(closes)
        perf = provider.get_performance("AAPL")
        expected = {"one_day_return", "one_week_return", "one_month_return",
                    "three_month_return", "six_month_return", "ytd_return", "one_year_return"}
        assert set(perf.keys()) == expected
        assert perf["one_year_return"] is not None


# ---------------------------------------------------------------------------
# get_fundamentals / get_earnings
# ---------------------------------------------------------------------------

class TestFundamentalsFamily:
    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_fundamentals_extracts_documented_fields(self, mock_ticker, provider):
        mock_ticker.return_value.info = {
            "longName": "Apple Inc.",
            "sector": "Technology",
            "industry": "Consumer Electronics",
            "longBusinessSummary": "Designs gadgets.",
            "fullTimeEmployees": 164_000,
            "website": "https://apple.com",
            "marketCap": 3_500_000_000_000,
            "enterpriseValue": 3_400_000_000_000,
            "trailingPE": 35.5,
            "enterpriseToEbitda": 25.0,
            "enterpriseToRevenue": 8.0,
            "returnOnEquity": 1.5,
            "returnOnAssets": 0.3,
            "currentRatio": 1.0,
            "freeCashflow": 100_000_000_000,
            "dividendYield": 0.0044,
            "beta": 1.2,
            "fiftyTwoWeekLow": 165.0,
            "fiftyTwoWeekHigh": 260.0,
            "companyOfficers": [{"title": "Chief Executive Officer", "name": "Tim Cook"}],
        }
        f = provider.get_fundamentals("AAPL")
        assert f["company_name"] == "Apple Inc."
        assert f["sector"] == "Technology"
        assert f["pe_ratio"] == 35.5
        assert f["ceo"] == "Tim Cook"
        assert f["52w_range"] == "165.0 - 260.0"
        assert f["roic"] is None  # not exposed by yfinance.info
        # FCF yield = freeCashflow / marketCap
        assert f["free_cash_flow_yield"] == pytest.approx(100_000_000_000 / 3_500_000_000_000)

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_fundamentals_empty_info_raises(self, mock_ticker, provider):
        mock_ticker.return_value.info = {}
        with pytest.raises(SymbolNotFoundError):
            provider.get_fundamentals("BAD")

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_earnings_parses_quarterly_dataframe(self, mock_ticker, provider):
        # quarterly_income_stmt: columns = quarter timestamps, rows = line items.
        cols = pd.to_datetime(["2026-03-31", "2025-12-31"])
        df = pd.DataFrame(
            {
                cols[0]: [100_000_000_000, 25_000_000_000, 1.50, 1.49],
                cols[1]: [95_000_000_000, 23_000_000_000, 1.40, 1.39],
            },
            index=["Total Revenue", "Net Income", "Basic EPS", "Diluted EPS"],
        )
        mock_ticker.return_value.quarterly_income_stmt = df
        e = provider.get_earnings("AAPL")
        assert "quarterly" in e
        assert len(e["quarterly"]) == 2
        first = e["quarterly"][0]
        assert first["revenue"] == 100_000_000_000
        assert first["net_income"] == 25_000_000_000
        assert first["eps"] == 1.50
        assert first["eps_diluted"] == 1.49
        assert first["fiscal_year"] == "2026"

    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_earnings_empty_dataframe_raises(self, mock_ticker, provider):
        mock_ticker.return_value.quarterly_income_stmt = pd.DataFrame()
        with pytest.raises(SymbolNotFoundError):
            provider.get_earnings("BAD")


# ---------------------------------------------------------------------------
# Error translation
# ---------------------------------------------------------------------------

class TestErrorTranslation:
    @patch("app.lib.providers.yfinance.yf.Ticker")
    def test_arbitrary_exception_becomes_provider_error(self, mock_ticker, provider):
        mock_ticker.side_effect = RuntimeError("boom")
        with pytest.raises(ProviderError):
            provider.get_quote("AAPL")
