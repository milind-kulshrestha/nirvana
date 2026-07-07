"""PolymarketProvider — Gamma API parsing and error handling."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.lib.providers.base import ProviderError, ProviderTimeoutError
from app.lib.providers.polymarket import PolymarketProvider, _normalize_market


# Gamma returns numbers-as-strings and JSON-encoded-list-as-string fields.
_RAW_MARKET = {
    "id": "512329",
    "question": "Will the Fed cut rates in September?",
    "slug": "fed-cut-september",
    "outcomePrices": '["0.65", "0.35"]',
    "bestBid": 0.64,
    "bestAsk": 0.66,
    "lastTradePrice": 0.65,
    "volume": "123456.78",
    "volume24hr": "2345.6",
    "liquidity": "50000.0",
    "endDate": "2026-09-30T00:00:00Z",
    "category": "Economics",
    "active": True,
    "closed": False,
    "archived": False,
    "events": [{"ticker": "fed-september", "title": "Fed September meeting"}],
}


class TestNormalizeMarket:
    def test_core_fields(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["platform"] == "polymarket"
        assert m["market_id"] == "512329"
        assert m["question"] == "Will the Fed cut rates in September?"
        assert m["status"] == "active"
        assert m["category"] == "Economics"
        assert m["url"] == "https://polymarket.com/market/fed-cut-september"

    def test_prices_already_zero_to_one(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["yes_bid"] == 0.64
        assert m["yes_ask"] == 0.66
        # NO side is the complement of the YES side.
        assert m["no_bid"] == pytest.approx(0.34)
        assert m["no_ask"] == pytest.approx(0.36)
        assert m["yes_mid"] == pytest.approx(0.65)
        assert m["yes_spread"] == pytest.approx(0.02)

    def test_stringified_numbers_parsed(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["volume"] == pytest.approx(123456.78)
        assert m["volume_24h"] == pytest.approx(2345.6)
        assert m["liquidity"] == pytest.approx(50000.0)

    def test_stringified_outcome_prices_parsed(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["outcome_prices"] == [0.65, 0.35]

    def test_missing_bid_ask_falls_back_to_outcome_prices(self):
        raw = {**_RAW_MARKET}
        del raw["bestBid"], raw["bestAsk"]
        m = _normalize_market(raw)
        assert m["yes_mid"] == pytest.approx(0.65)
        assert m["yes_bid"] is None

    def test_status_mapping(self):
        assert (
            _normalize_market({**_RAW_MARKET, "active": False, "closed": True})[
                "status"
            ]
            == "closed"
        )
        assert (
            _normalize_market({**_RAW_MARKET, "closed": True, "resolvedBy": "0xabc"})[
                "status"
            ]
            == "settled"
        )
        # resolvedBy is the resolution-oracle address and is present on ALL
        # Gamma markets — it only means "settled" once the market has closed.
        assert (
            _normalize_market({**_RAW_MARKET, "resolvedBy": "0xabc"})["status"]
            == "active"
        )
        assert (
            _normalize_market({**_RAW_MARKET, "active": False, "archived": True})[
                "status"
            ]
            == "cancelled"
        )

    def test_days_until_close_present(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["close_time"] == "2026-09-30T00:00:00+00:00"
        # endDate is in the future relative to the repo's era or past — just a number or None.
        assert m["days_until_close"] is None or isinstance(m["days_until_close"], float)

    def test_garbage_outcome_prices_tolerated(self):
        m = _normalize_market({**_RAW_MARKET, "outcomePrices": "not json"})
        assert m["outcome_prices"] is None


class TestGetMarkets:
    def _response(self, payload, status_code=200):
        resp = MagicMock(spec=httpx.Response)
        resp.status_code = status_code
        resp.json.return_value = payload
        resp.raise_for_status = MagicMock()
        return resp

    def test_fetches_and_normalizes(self):
        with patch("app.lib.providers.polymarket.httpx.get") as mock_get:
            mock_get.return_value = self._response([_RAW_MARKET])
            markets = PolymarketProvider().get_markets(limit=5)
        assert len(markets) == 1
        assert markets[0]["platform"] == "polymarket"
        params = mock_get.call_args.kwargs["params"]
        assert params["active"] is True
        assert params["closed"] is False

    def test_query_filters_client_side(self):
        other = {**_RAW_MARKET, "id": "9", "question": "Will BTC hit 200k?"}
        with patch("app.lib.providers.polymarket.httpx.get") as mock_get:
            mock_get.return_value = self._response([_RAW_MARKET, other])
            markets = PolymarketProvider().get_markets(query="fed", limit=5)
        assert [m["market_id"] for m in markets] == ["512329"]

    def test_timeout_becomes_provider_timeout(self):
        with patch(
            "app.lib.providers.polymarket.httpx.get",
            side_effect=httpx.TimeoutException("slow"),
        ):
            with pytest.raises(ProviderTimeoutError):
                PolymarketProvider().get_markets()

    def test_http_error_becomes_provider_error(self):
        with patch(
            "app.lib.providers.polymarket.httpx.get",
            side_effect=httpx.HTTPError("boom"),
        ):
            with pytest.raises(ProviderError):
                PolymarketProvider().get_markets()


class TestGetMarket:
    def test_single_market(self):
        resp = MagicMock(spec=httpx.Response)
        resp.status_code = 200
        resp.json.return_value = _RAW_MARKET
        resp.raise_for_status = MagicMock()
        with patch(
            "app.lib.providers.polymarket.httpx.get", return_value=resp
        ) as mock_get:
            m = PolymarketProvider().get_market("512329")
        assert m["market_id"] == "512329"
        assert "/markets/512329" in mock_get.call_args.args[0]

    def test_404_becomes_symbol_not_found(self):
        from app.lib.providers.base import SymbolNotFoundError

        resp = MagicMock(spec=httpx.Response)
        resp.status_code = 404
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "404", request=MagicMock(), response=resp
        )
        with patch("app.lib.providers.polymarket.httpx.get", return_value=resp):
            with pytest.raises(SymbolNotFoundError):
                PolymarketProvider().get_market("nope")
