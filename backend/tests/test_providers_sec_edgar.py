"""SECEdgarProvider — Form 4 parsing and HTTP error handling."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.lib.providers.base import (
    FilingsProvider,
    ProviderError,
    ProviderTimeoutError,
)
from app.lib.providers.sec_edgar import SECEdgarProvider, _parse_form4_xml


_FORM4_BUY = """<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <rptOwnerName>Doe, Jane</rptOwnerName>
    <officerTitle>Director</officerTitle>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-04-15</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>1000</value></transactionShares>
        <transactionPricePerShare><value>150.50</value></transactionPricePerShare>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
"""

_FORM4_SELL = _FORM4_BUY.replace("<transactionCode>P</transactionCode>",
                                 "<transactionCode>S</transactionCode>")

_FORM4_OPTION_EXERCISE = _FORM4_BUY.replace("<transactionCode>P</transactionCode>",
                                            "<transactionCode>M</transactionCode>")

_FORM4_MALFORMED = "<not xml"


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------

def test_implements_filings_protocol():
    assert isinstance(SECEdgarProvider(), FilingsProvider)


# ---------------------------------------------------------------------------
# _parse_form4_xml — pure function, no I/O
# ---------------------------------------------------------------------------

class TestParseForm4:
    def test_purchase_becomes_buy(self):
        rows = _parse_form4_xml(_FORM4_BUY, filing_date="2026-04-16")
        assert len(rows) == 1
        r = rows[0]
        assert r["transaction_type"] == "buy"
        assert r["insider_name"] == "Doe, Jane"
        assert r["insider_title"] == "Director"
        assert r["shares"] == 1000
        assert r["value"] == 150500.0  # 1000 * 150.50
        assert r["date"] == "2026-04-15"

    def test_sale_becomes_sell(self):
        rows = _parse_form4_xml(_FORM4_SELL, filing_date="2026-04-16")
        assert rows[0]["transaction_type"] == "sell"

    def test_option_exercise_excluded(self):
        rows = _parse_form4_xml(_FORM4_OPTION_EXERCISE, filing_date="2026-04-16")
        assert rows == []

    def test_malformed_xml_returns_empty(self):
        rows = _parse_form4_xml(_FORM4_MALFORMED, filing_date="2026-04-16")
        assert rows == []

    def test_missing_transaction_date_falls_back_to_filing_date(self):
        xml = _FORM4_BUY.replace(
            "<transactionDate><value>2026-04-15</value></transactionDate>", ""
        )
        rows = _parse_form4_xml(xml, filing_date="2026-04-16")
        assert rows[0]["date"] == "2026-04-16"


# ---------------------------------------------------------------------------
# get_insider_trading — HTTP layer mocked
# ---------------------------------------------------------------------------

def _http_response(json_data=None, text=None, status=200):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = json_data
    resp.text = text or ""
    resp.raise_for_status = MagicMock()
    return resp


class TestGetInsiderTrading:
    @patch("app.lib.providers.sec_edgar.httpx.get")
    def test_no_form4_filings_returns_empty(self, mock_get):
        mock_get.side_effect = [
            # company_tickers.json
            _http_response(json_data={"0": {"ticker": "AAPL", "cik_str": 320193}}),
            # submissions
            _http_response(json_data={"filings": {"recent": {
                "form": ["10-K", "10-Q"],
                "filingDate": ["2026-01-01", "2026-04-01"],
                "accessionNumber": ["0000320193-26-000001", "0000320193-26-000002"],
                "primaryDocument": ["aapl-10k.htm", "aapl-10q.htm"],
            }}}),
        ]
        provider = SECEdgarProvider()
        assert provider.get_insider_trading("AAPL") == []

    @patch("app.lib.providers.sec_edgar.httpx.get")
    def test_form4_filing_parsed_into_trades(self, mock_get):
        mock_get.side_effect = [
            _http_response(json_data={"0": {"ticker": "AAPL", "cik_str": 320193}}),
            _http_response(json_data={"filings": {"recent": {
                "form": ["4"],
                "filingDate": ["2026-04-16"],
                "accessionNumber": ["0000320193-26-000003"],
                "primaryDocument": ["xslF345X05/wf-form4.xml"],
            }}}),
            _http_response(text=_FORM4_BUY),
        ]
        rows = SECEdgarProvider().get_insider_trading("AAPL")
        assert len(rows) == 1
        assert rows[0]["insider_name"] == "Doe, Jane"
        assert rows[0]["transaction_type"] == "buy"

    @patch("app.lib.providers.sec_edgar.httpx.get")
    def test_unknown_ticker_returns_empty(self, mock_get):
        mock_get.return_value = _http_response(json_data={
            "0": {"ticker": "AAPL", "cik_str": 320193},
        })
        assert SECEdgarProvider().get_insider_trading("NOPE") == []

    @patch("app.lib.providers.sec_edgar.httpx.get")
    def test_timeout_translated_to_provider_timeout(self, mock_get):
        mock_get.side_effect = httpx.TimeoutException("timeout")
        with pytest.raises(ProviderTimeoutError):
            SECEdgarProvider().get_insider_trading("AAPL")

    @patch("app.lib.providers.sec_edgar.httpx.get")
    def test_other_exception_translated_to_provider_error(self, mock_get):
        mock_get.side_effect = RuntimeError("boom")
        with pytest.raises(ProviderError):
            SECEdgarProvider().get_insider_trading("AAPL")
