"""Prediction-markets REST API (issue #143).

Thin HTTP layer over the prediction-markets data layer. Every handler consumes
an envelope (``{"data", "meta"}``) and maps ``meta.error_class`` to an HTTP
status per the securities-route conventions (``routes/securities.py``). No
provider or DuckDB access happens here.
"""

import logging

from fastapi import APIRouter, HTTPException

from app.lib import market_cache, prediction_arbitrage, prediction_markets

router = APIRouter()
logger = logging.getLogger(__name__)

# error_class -> HTTP status. Default (incl. ProviderError / unknown) is 502.
_STATUS_BY_ERROR_CLASS = {
    "SymbolNotFoundError": 404,
    "ProviderTimeoutError": 504,
    "ProviderUnavailableError": 503,
}


def _data_or_raise(env: dict):
    """Return ``env['data']`` on success; raise the mapped HTTPException on a failure envelope."""
    if env["data"] is not None:
        return env["data"]
    meta = env["meta"]
    err_class = meta.get("error_class")
    detail = meta.get("error", "unavailable")
    status = _STATUS_BY_ERROR_CLASS.get(err_class, 502)
    logger.warning("prediction-markets fetch failed: %s (%s)", detail, err_class)
    raise HTTPException(status_code=status, detail=detail)


def _validate_platform(platform: str) -> None:
    if platform not in prediction_markets.PLATFORMS:
        raise HTTPException(status_code=404, detail=f"Unknown platform {platform!r}")


@router.get("/search")
async def search_markets(
    q: str | None = None,
    platform: str | None = None,
    status: str = "active",
    limit: int = 50,
):
    """Browse/search markets across both platforms (or one, if ``platform`` given)."""
    if platform is not None:
        _validate_platform(platform)
    env = prediction_markets.get_markets(
        platform=platform, status=status, query=q, limit=limit
    )
    return {"markets": _data_or_raise(env)}


@router.get("/arbitrage")
async def latest_arbitrage():
    """Return the most recent persisted arbitrage scan (empty list if none)."""
    return {"opportunities": market_cache.get_latest_arbitrage_scan()}


@router.post("/arbitrage/scan")
async def run_arbitrage():
    """Trigger a fresh cross-platform arbitrage scan and return it."""
    return prediction_arbitrage.run_arbitrage_scan()


@router.get("/{platform}/{market_id}")
async def market_detail(platform: str, market_id: str):
    """Return one market's detail envelope data."""
    _validate_platform(platform)
    env = prediction_markets.get_market(platform, market_id)
    return {"market": _data_or_raise(env)}
