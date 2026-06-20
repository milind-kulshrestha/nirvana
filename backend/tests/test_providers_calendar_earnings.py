"""YFinanceProvider.get_earnings_calendar — next-earnings-date lookup with mocked yfinance."""

from __future__ import annotations

import datetime
from unittest.mock import MagicMock, patch

import pytest

from app.lib.providers.yfinance import YFinanceProvider


@pytest.fixture
def provider():
    return YFinanceProvider(timeout_s=5.0)


@patch("app.lib.providers.yfinance.yf.Ticker")
def test_returns_earliest_earnings_date_and_estimate(mock_ticker, provider):
    instance = MagicMock()
    instance.calendar = {
        "Earnings Date": [datetime.date(2026, 7, 30), datetime.date(2026, 7, 31)],
        "Earnings Average": 1.23,
    }
    mock_ticker.return_value = instance

    result = provider.get_earnings_calendar("AAPL")
    assert result == {"date": "2026-07-30", "eps_estimate": 1.23}


@patch("app.lib.providers.yfinance.yf.Ticker")
def test_returns_none_when_no_earnings_date(mock_ticker, provider):
    instance = MagicMock()
    instance.calendar = {"Earnings Average": 1.0}
    mock_ticker.return_value = instance

    assert provider.get_earnings_calendar("AAPL") is None


@patch("app.lib.providers.yfinance.yf.Ticker")
def test_handles_datetime_and_string_dates(mock_ticker, provider):
    instance = MagicMock()
    instance.calendar = {"Earnings Date": ["2026-08-01"]}
    mock_ticker.return_value = instance

    result = provider.get_earnings_calendar("MSFT")
    assert result["date"] == "2026-08-01"
    assert result["eps_estimate"] is None
