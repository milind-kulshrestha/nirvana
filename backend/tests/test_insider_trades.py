"""End-to-end insider trading tests through market_data + securities route.

Covers:
- ``market_data.get_insider_trading`` envelope shape over a mocked SEC EDGAR HTTP layer.
- ``GET /api/securities/{symbol}/insider-trades`` summary computation.

Form 4 XML parsing and CIK lookup unit tests live in
``tests/test_providers_sec_edgar.py``.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock
import duckdb

from fastapi import FastAPI
from fastapi.testclient import TestClient

# Transaction dates must stay inside the route's rolling 90-day summary
# window, so they're computed relative to today rather than hardcoded.
_BUY_DATE = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
_SELL_DATE = (datetime.now() - timedelta(days=12)).strftime("%Y-%m-%d")
_RSU_DATE = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d")


@pytest.fixture
def mock_cache(monkeypatch):
    """In-memory DuckDB so the orchestrator's cache is per-test isolated."""
    conn = duckdb.connect(":memory:")
    monkeypatch.setattr("app.lib.market_cache._connection", conn)
    from app.lib import market_cache

    market_cache._init_tables(conn)
    return conn


@pytest.fixture(autouse=True)
def fresh_registry():
    """Reset the provider registry so each test gets a clean SECEdgarProvider
    (CIK cache is per-instance now)."""
    from app.lib.providers import registry

    registry.reset_registry()
    yield
    registry.reset_registry()


SAMPLE_FORM4_BUY = f"""<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <rptOwnerName>Jane Doe</rptOwnerName>
    <officerTitle>CEO</officerTitle>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>{_BUY_DATE}</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>5000</value></transactionShares>
        <transactionPricePerShare><value>150.00</value></transactionPricePerShare>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>"""

SAMPLE_FORM4_SELL = f"""<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <rptOwnerName>John Smith</rptOwnerName>
    <officerTitle>CFO</officerTitle>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>{_SELL_DATE}</value></transactionDate>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>10000</value></transactionShares>
        <transactionPricePerShare><value>148.00</value></transactionPricePerShare>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>"""

SAMPLE_FORM4_RSU = f"""<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <rptOwnerName>RSU Person</rptOwnerName>
    <officerTitle>VP</officerTitle>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>{_RSU_DATE}</value></transactionDate>
      <transactionCoding><transactionCode>M</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>1000</value></transactionShares>
        <transactionPricePerShare><value>0</value></transactionPricePerShare>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>"""

MOCK_SUBMISSIONS = {
    "filings": {
        "recent": {
            "form": ["4", "4", "4", "10-K"],
            "filingDate": ["2026-03-15", "2026-03-10", "2026-03-05", "2026-02-01"],
            "accessionNumber": [
                "0001-26-000001",
                "0002-26-000002",
                "0003-26-000003",
                "0004-26-000004",
            ],
            "primaryDocument": [
                "xslF345X05/form4.xml",
                "form4_sell.xml",
                "xslF345X05/form4_rsu.xml",
                "10k.htm",
            ],
        }
    }
}

MOCK_TICKERS = {
    "0": {"cik_str": 320193, "ticker": "AAPL"},
    "1": {"cik_str": 789019, "ticker": "MSFT"},
}


def _mock_httpx_get(url, **kwargs):
    resp = MagicMock()
    resp.status_code = 200
    resp.raise_for_status = MagicMock()

    if "company_tickers.json" in url:
        resp.json.return_value = MOCK_TICKERS
    elif "submissions/CIK" in url:
        resp.json.return_value = MOCK_SUBMISSIONS
    elif "000126000001/form4.xml" in url:
        resp.text = SAMPLE_FORM4_BUY
    elif "000226000002/form4_sell.xml" in url:
        resp.text = SAMPLE_FORM4_SELL
    elif "000326000003/form4_rsu.xml" in url:
        resp.text = SAMPLE_FORM4_RSU
    else:
        resp.raise_for_status.side_effect = Exception(f"Unexpected URL: {url}")
    return resp


# ---------------------------------------------------------------------------
# Orchestrator (market_data.get_insider_trading) returns an envelope
# ---------------------------------------------------------------------------


class TestGetInsiderTradingEnvelope:
    def test_returns_normalized_trades(self, mock_cache):
        from app.lib import market_data

        with patch(
            "app.lib.providers.sec_edgar.httpx.get", side_effect=_mock_httpx_get
        ):
            env = market_data.get_insider_trading("AAPL")

        assert "data" in env and "meta" in env
        trades = env["data"]
        assert len(trades) == 2  # RSU (M code) filtered out
        assert trades[0]["insider_name"] == "Jane Doe"
        assert trades[0]["transaction_type"] == "buy"
        assert trades[0]["shares"] == 5000
        assert trades[0]["value"] == 750000.0
        assert trades[1]["transaction_type"] == "sell"

    def test_caches_result(self, mock_cache):
        from app.lib import market_data

        with patch(
            "app.lib.providers.sec_edgar.httpx.get", side_effect=_mock_httpx_get
        ) as mock_get:
            market_data.get_insider_trading("AAPL")
            count_after_first = mock_get.call_count
            market_data.get_insider_trading("AAPL")
        # Second call should hit the fundamentals cache; no new HTTP requests.
        assert mock_get.call_count == count_after_first

    def test_unknown_symbol_returns_empty_envelope(self, mock_cache):
        from app.lib import market_data

        with patch(
            "app.lib.providers.sec_edgar.httpx.get", side_effect=_mock_httpx_get
        ):
            env = market_data.get_insider_trading("ZZZZZ")
        assert env["data"] == []

    def test_api_failure_yields_failure_envelope(self, mock_cache):
        from app.lib import market_data

        with patch(
            "app.lib.providers.sec_edgar.httpx.get",
            side_effect=Exception("network error"),
        ):
            env = market_data.get_insider_trading("AAPL")
        # All-providers-failed → failure envelope.
        assert env["data"] is None
        assert env["meta"]["source"] == "unavailable"
        assert env["meta"].get("error_class") in {
            "ProviderError",
            "ProviderTimeoutError",
        }


# ---------------------------------------------------------------------------
# Route-level summary computation
# ---------------------------------------------------------------------------


@pytest.fixture
def client(mock_cache):
    from app.routes.securities import router

    test_app = FastAPI()
    test_app.include_router(router, prefix="/api/securities")
    return TestClient(test_app)


class TestInsiderTradesEndpoint:
    def test_returns_trades_with_summary(self, client):
        with patch(
            "app.lib.providers.sec_edgar.httpx.get", side_effect=_mock_httpx_get
        ):
            response = client.get("/api/securities/AAPL/insider-trades")

        assert response.status_code == 200
        body = response.json()
        assert body["summary"]["total_buys"] == 1
        assert body["summary"]["total_sells"] == 1
        assert body["summary"]["buy_value"] == 750000.0
        assert body["summary"]["sell_value"] == 1480000.0
        assert body["summary"]["net_value"] == 750000.0 - 1480000.0
        assert len(body["trades"]) == 2

    def test_empty_insider_trades(self, client):
        with patch(
            "app.lib.providers.sec_edgar.httpx.get", side_effect=_mock_httpx_get
        ):
            response = client.get("/api/securities/ZZZZZ/insider-trades")

        assert response.status_code == 200
        body = response.json()
        assert body["trades"] == []
        assert body["summary"]["total_buys"] == 0
        assert body["summary"]["total_sells"] == 0
