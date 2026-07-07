"""Kalshi provider — signed REST API (trade-api/v2).

Returns raw normalized market dicts; envelope wrapping is the orchestrator's
responsibility (`app.lib.prediction_markets`).

Auth is RSA-PSS request signing: the message is
``str(ms_timestamp) + METHOD + "/trade-api/v2" + path`` where ``path`` carries
NO query string, hashed with SHA-256 and signed with PSS/MGF1-SHA256 using
``salt_length=DIGEST_LENGTH``. Credentials are optional at construction time;
calls raise a clear ``ProviderError`` when they're absent so Polymarket-only
setups keep working.

Kalshi prices arrive in cents (0-100) and liquidity in cents — normalized here
to 0-1 probabilities and USD. ``volume`` is a contract count and passes through.
"""

from __future__ import annotations

import base64
import logging
import time

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from app.config import settings
from app.lib.providers.base import (
    ProviderError,
    ProviderTimeoutError,
    SymbolNotFoundError,
)
from app.lib.providers.prediction_common import (
    derive_price_fields,
    normalize_price,
    parse_close_time,
)

logger = logging.getLogger(__name__)

_API_BASE = "https://api.elections.kalshi.com/trade-api/v2"
_API_PREFIX = "/trade-api/v2"

_STATUS_MAP = {
    "initialized": "pending",
    "unopened": "pending",
    "open": "active",
    "active": "active",
    "closed": "closed",
    "settled": "settled",
    "determined": "settled",
    "finalized": "settled",
    "paused": "suspended",
    "cancelled": "cancelled",
    "voided": "cancelled",
}

# Normalized status -> the filter value Kalshi's GET /markets expects.
_STATUS_FILTER = {"active": "open", "closed": "closed", "settled": "settled"}


def _normalize_market(raw: dict) -> dict:
    yes_bid = normalize_price(raw.get("yes_bid"), scale="cents")
    yes_ask = normalize_price(raw.get("yes_ask"), scale="cents")
    close_time, days_until_close = parse_close_time(raw.get("close_time"))
    ticker = raw.get("ticker")
    liquidity_cents = raw.get("liquidity")

    market = {
        "platform": "kalshi",
        "market_id": ticker,
        "ticker": ticker,
        "event_ticker": raw.get("event_ticker"),
        "question": raw.get("title"),
        "category": raw.get("category"),
        "status": _STATUS_MAP.get(raw.get("status") or "", "pending"),
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "no_bid": normalize_price(raw.get("no_bid"), scale="cents"),
        "no_ask": normalize_price(raw.get("no_ask"), scale="cents"),
        "last_price": normalize_price(raw.get("last_price"), scale="cents"),
        "outcome_prices": None,
        "volume": raw.get("volume"),
        "volume_24h": raw.get("volume_24h"),
        "liquidity": liquidity_cents / 100.0 if liquidity_cents is not None else None,
        "open_interest": raw.get("open_interest"),
        "close_time": close_time,
        "days_until_close": days_until_close,
        "url": f"https://kalshi.com/markets/{ticker}" if ticker else None,
    }
    return derive_price_fields(market)


class KalshiProvider:
    """Prediction-market provider backed by Kalshi's signed REST API."""

    name = "kalshi"

    def __init__(
        self,
        api_key_id: str | None = None,
        private_key_pem: str | None = None,
        timeout_s: float = 10.0,
    ):
        self.api_key_id = (
            api_key_id if api_key_id is not None else settings.KALSHI_API_KEY_ID
        )
        self._pem = (
            private_key_pem
            if private_key_pem is not None
            else settings.KALSHI_PRIVATE_KEY_PEM
        )
        self.timeout_s = timeout_s
        self._private_key = None

    # ------------------------------------------------------------------
    # Signing
    # ------------------------------------------------------------------

    def _load_key(self):
        if self._private_key is not None:
            return self._private_key
        if not self.api_key_id or not self._pem:
            raise ProviderError(
                "Kalshi credentials not configured — set kalshi_api_key_id and "
                "kalshi_private_key_pem in ~/.nirvana/config.json (or env vars)."
            )
        pem = self._pem
        # The config value may be the PEM itself or a path to a .pem file.
        if not pem.lstrip().startswith("-----BEGIN"):
            try:
                with open(pem) as f:
                    pem = f.read()
            except OSError as exc:
                raise ProviderError(
                    f"Kalshi private key file unreadable: {exc}"
                ) from exc
        try:
            self._private_key = serialization.load_pem_private_key(
                pem.encode(), password=None
            )
        except ValueError as exc:
            raise ProviderError(f"Kalshi private key invalid: {exc}") from exc
        return self._private_key

    def _request_headers(self, method: str, path: str) -> dict:
        """Signed headers for ``path`` (query string is excluded from the signature)."""
        key = self._load_key()
        timestamp = str(int(time.time() * 1000))
        message = timestamp + method + _API_PREFIX + path.split("?")[0]
        signature = key.sign(
            message.encode(),
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            ),
            hashes.SHA256(),
        )
        return {
            "Content-Type": "application/json",
            "KALSHI-ACCESS-KEY": self.api_key_id,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode(),
            "KALSHI-ACCESS-TIMESTAMP": timestamp,
        }

    # ------------------------------------------------------------------
    # API
    # ------------------------------------------------------------------

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            resp = httpx.get(
                _API_BASE + path,
                params=params,
                headers=self._request_headers("GET", path),
                timeout=self.timeout_s,
            )
            if resp.status_code == 404:
                raise SymbolNotFoundError(f"Kalshi {path!r} not found")
            resp.raise_for_status()
            return resp.json()
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Kalshi timeout") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Kalshi error: {exc}") from exc

    def get_markets(
        self, status: str = "active", query: str | None = None, limit: int = 50
    ) -> list[dict]:
        """Return normalized markets, walking pagination cursors up to ``limit``.

        Kalshi has no text-search param, so ``query`` filters client-side.
        """
        fetch_target = max(limit * 4, 200) if query else limit
        markets: list[dict] = []
        cursor = None
        while len(markets) < fetch_target:
            params: dict = {"limit": min(fetch_target - len(markets), 200)}
            filter_value = _STATUS_FILTER.get(status)
            if filter_value:
                params["status"] = filter_value
            if cursor:
                params["cursor"] = cursor
            payload = self._get("/markets", params)
            batch = payload.get("markets") or []
            markets.extend(_normalize_market(raw) for raw in batch)
            cursor = payload.get("cursor")
            if not cursor or not batch:
                break

        if query:
            q = query.lower()
            markets = [m for m in markets if q in (m["question"] or "").lower()]
        return markets[:limit]

    def get_market(self, market_id: str) -> dict:
        payload = self._get(f"/markets/{market_id}")
        raw = payload.get("market")
        if not raw:
            raise SymbolNotFoundError(f"Kalshi market {market_id!r} not found")
        return _normalize_market(raw)
