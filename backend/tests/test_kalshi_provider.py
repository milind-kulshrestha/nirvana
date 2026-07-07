"""KalshiProvider — RSA-PSS request signing, cents normalization, cred handling."""

from __future__ import annotations

import base64
from unittest.mock import MagicMock, patch

import httpx
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.lib.providers.base import ProviderError, ProviderTimeoutError
from app.lib.providers.kalshi import KalshiProvider, _normalize_market


@pytest.fixture(scope="module")
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def pem(rsa_key):
    return rsa_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()


def _provider(pem):
    return KalshiProvider(api_key_id="test-key-id", private_key_pem=pem)


# Kalshi REST market object: prices in cents (0-100), liquidity in cents.
_RAW_MARKET = {
    "ticker": "KXHIGHNY-26JUL07-B85.5",
    "event_ticker": "KXHIGHNY-26JUL07",
    "title": "Will the high temp in NYC be above 85.5 on Jul 7?",
    "status": "active",
    "yes_bid": 64,
    "yes_ask": 66,
    "no_bid": 34,
    "no_ask": 36,
    "last_price": 65,
    "volume": 12000,
    "volume_24h": 800,
    "open_interest": 5000,
    "liquidity": 5000000,
    "open_time": "2026-07-01T14:00:00Z",
    "close_time": "2026-07-08T02:00:00Z",
}


class TestSigning:
    def test_headers_present(self, pem):
        headers = _provider(pem)._request_headers("GET", "/markets")
        assert headers["KALSHI-ACCESS-KEY"] == "test-key-id"
        assert headers["KALSHI-ACCESS-TIMESTAMP"].isdigit()
        assert headers["KALSHI-ACCESS-SIGNATURE"]

    def test_signature_verifies_with_public_key(self, rsa_key, pem):
        """Golden test: signature must verify over ts + method + /trade-api/v2 + path."""
        headers = _provider(pem)._request_headers("GET", "/markets")
        ts = headers["KALSHI-ACCESS-TIMESTAMP"]
        message = f"{ts}GET/trade-api/v2/markets".encode()
        rsa_key.public_key().verify(
            base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]),
            message,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            ),
            hashes.SHA256(),
        )  # raises InvalidSignature on failure

    def test_query_string_excluded_from_signed_path(self, rsa_key, pem):
        """The classic mistake: signing the query string breaks auth."""
        headers = _provider(pem)._request_headers("GET", "/markets?limit=1&status=open")
        ts = headers["KALSHI-ACCESS-TIMESTAMP"]
        message = f"{ts}GET/trade-api/v2/markets".encode()
        rsa_key.public_key().verify(
            base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]),
            message,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            ),
            hashes.SHA256(),
        )

    def test_wrong_message_fails_verification(self, rsa_key, pem):
        headers = _provider(pem)._request_headers("GET", "/markets")
        with pytest.raises(InvalidSignature):
            rsa_key.public_key().verify(
                base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]),
                b"tampered",
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.DIGEST_LENGTH,
                ),
                hashes.SHA256(),
            )


class TestCredentials:
    def test_missing_creds_raise_provider_error(self, monkeypatch):
        monkeypatch.delenv("KALSHI_API_KEY_ID", raising=False)
        monkeypatch.delenv("KALSHI_PRIVATE_KEY_PEM", raising=False)
        provider = KalshiProvider(api_key_id="", private_key_pem="")
        with pytest.raises(ProviderError, match="credentials"):
            provider.get_markets()

    def test_pem_file_path_accepted(self, pem, tmp_path):
        key_file = tmp_path / "key.pem"
        key_file.write_text(pem)
        provider = KalshiProvider(api_key_id="k", private_key_pem=str(key_file))
        assert provider._request_headers("GET", "/markets")["KALSHI-ACCESS-SIGNATURE"]


class TestNormalizeMarket:
    def test_cents_normalized_to_probability(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["platform"] == "kalshi"
        assert m["market_id"] == "KXHIGHNY-26JUL07-B85.5"
        assert m["yes_bid"] == pytest.approx(0.64)
        assert m["yes_ask"] == pytest.approx(0.66)
        assert m["no_bid"] == pytest.approx(0.34)
        assert m["yes_mid"] == pytest.approx(0.65)
        assert m["last_price"] == pytest.approx(0.65)

    def test_liquidity_cents_to_usd(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["liquidity"] == pytest.approx(50000.0)
        # volume is contract counts on Kalshi — passed through untouched.
        assert m["volume"] == 12000

    def test_status_mapping(self):
        assert (
            _normalize_market({**_RAW_MARKET, "status": "settled"})["status"]
            == "settled"
        )
        assert (
            _normalize_market({**_RAW_MARKET, "status": "open"})["status"] == "active"
        )
        assert (
            _normalize_market({**_RAW_MARKET, "status": "paused"})["status"]
            == "suspended"
        )

    def test_url(self):
        m = _normalize_market(_RAW_MARKET)
        assert m["url"] == "https://kalshi.com/markets/KXHIGHNY-26JUL07-B85.5"


class TestGetMarkets:
    def _response(self, payload):
        resp = MagicMock(spec=httpx.Response)
        resp.status_code = 200
        resp.json.return_value = payload
        resp.raise_for_status = MagicMock()
        return resp

    def test_fetch_and_normalize(self, pem):
        with patch("app.lib.providers.kalshi.httpx.get") as mock_get:
            mock_get.return_value = self._response(
                {"markets": [_RAW_MARKET], "cursor": ""}
            )
            markets = _provider(pem).get_markets(limit=5)
        assert len(markets) == 1
        assert markets[0]["yes_bid"] == pytest.approx(0.64)
        # normalized "active" status maps to Kalshi's "open" filter param
        assert mock_get.call_args.kwargs["params"]["status"] == "open"

    def test_cursor_pagination(self, pem):
        page1 = self._response({"markets": [_RAW_MARKET] * 2, "cursor": "next-page"})
        page2 = self._response(
            {"markets": [{**_RAW_MARKET, "ticker": "OTHER"}], "cursor": ""}
        )
        with patch("app.lib.providers.kalshi.httpx.get", side_effect=[page1, page2]):
            markets = _provider(pem).get_markets(limit=3)
        assert len(markets) == 3

    def test_timeout_becomes_provider_timeout(self, pem):
        with patch(
            "app.lib.providers.kalshi.httpx.get",
            side_effect=httpx.TimeoutException("slow"),
        ):
            with pytest.raises(ProviderTimeoutError):
                _provider(pem).get_markets()
