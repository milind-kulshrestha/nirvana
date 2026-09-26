"""Regression #291: every wrap_market_result shape must pass MarketEnvelopeResult.

wrap_market_result always emits meta.expires_at; the strict (extra="forbid")
result model once lacked it, so the stocks tool failed validation 100%.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.lib.agent.market_envelope import wrap_market_result
from app.lib.agent.result_models import MarketEnvelopeResult


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"expires_at": datetime.now(timezone.utc) + timedelta(days=30)},
        {"error": "boom", "error_class": "SymbolNotFoundError"},
    ],
)
def test_wrapped_envelope_validates(extra):
    env = wrap_market_result({"price": 1.0}, symbol="AAPL", source="yfinance", ttl_seconds=60, **extra)
    MarketEnvelopeResult.model_validate(env)
