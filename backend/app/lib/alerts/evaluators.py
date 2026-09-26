"""MVP built-in alert evaluators (issue #77).

Threshold price comparisons. The market snapshot is a plain dict; these read the
``price`` key. Keeping evaluators tiny and snapshot-shaped (rather than wiring
them to ``market_data`` directly) keeps them trivially unit-testable and lets the
monitor loop own data fetching.
"""

from app.lib.alerts.registry import Evaluator


def _threshold(params: dict) -> float:
    """Extract and validate the ``threshold`` param shared by price conditions."""
    if "threshold" not in params:
        raise ValueError("price condition requires a 'threshold' param")
    try:
        return float(params["threshold"])
    except (TypeError, ValueError) as e:
        raise ValueError(f"threshold must be numeric: {params['threshold']!r}") from e


#: Shared param descriptor for the threshold price conditions.
_THRESHOLD_SCHEMA = {
    "threshold": {"type": "number", "required": True, "label": "Threshold price"}
}


class PriceAboveEvaluator(Evaluator):
    """Trip when the latest price rises above ``threshold``."""

    condition_type = "price_above"
    label = "Price above"

    def validate(self, params: dict) -> None:
        _threshold(params)

    def evaluate(self, params: dict, snapshot: dict) -> bool:
        return float(snapshot["price"]) > _threshold(params)

    def param_schema(self) -> dict:
        return dict(_THRESHOLD_SCHEMA)


class PriceBelowEvaluator(Evaluator):
    """Trip when the latest price falls below ``threshold``."""

    condition_type = "price_below"
    label = "Price below"

    def validate(self, params: dict) -> None:
        _threshold(params)

    def evaluate(self, params: dict, snapshot: dict) -> bool:
        return float(snapshot["price"]) < _threshold(params)

    def param_schema(self) -> dict:
        return dict(_THRESHOLD_SCHEMA)


class ArbitrageOpportunityEvaluator(Evaluator):
    """Trip when the latest cross-platform arbitrage scan found an opportunity
    at or above ``min_profit_pct``.

    The snapshot carries ``best_profit_pct`` from the most recent persisted
    scan (``market_cache.get_latest_arbitrage_scan``); None means no scan data
    and never trips.
    """

    condition_type = "arbitrage_opportunity"
    label = "Prediction-market arbitrage"

    def validate(self, params: dict) -> None:
        if "min_profit_pct" not in params:
            raise ValueError("arbitrage condition requires a 'min_profit_pct' param")
        try:
            float(params["min_profit_pct"])
        except (TypeError, ValueError) as e:
            raise ValueError(
                f"min_profit_pct must be numeric: {params['min_profit_pct']!r}"
            ) from e

    def evaluate(self, params: dict, snapshot: dict) -> bool:
        best = snapshot.get("best_profit_pct")
        if best is None:
            return False
        return float(best) >= float(params["min_profit_pct"])

    def param_schema(self) -> dict:
        return {
            "min_profit_pct": {
                "type": "number",
                "required": True,
                "label": "Minimum profit %",
            }
        }


class NewsBreakingEvaluator(Evaluator):
    """Trip when gated breaking news on the symbol is important enough (#185).

    The eval job builds ``snapshot["breaking"]`` (the single best candidate
    after ``news_gating``, or None); this checks presence and importance
    against ``max(min_importance, sensitivity floor)``.
    """

    condition_type = "news_breaking"
    label = "Breaking news"

    def validate(self, params: dict) -> None:
        from app.lib.alerts.news_gating import DEFAULTS

        if "min_importance" in params:
            value = params["min_importance"]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"min_importance must be numeric: {value!r}")
            if not 0 <= value <= 100:
                raise ValueError(f"min_importance must be 0-100: {value!r}")
        sensitivity = params.get("sensitivity", DEFAULTS["sensitivity"])
        if sensitivity not in DEFAULTS["sensitivity_floors"]:
            raise ValueError(
                f"sensitivity must be one of {sorted(DEFAULTS['sensitivity_floors'])}"
            )

    def evaluate(self, params: dict, snapshot: dict) -> bool:
        from app.lib.alerts.news_gating import DEFAULTS

        candidate = snapshot.get("breaking")
        if not candidate:
            return False
        floor = DEFAULTS["sensitivity_floors"][
            params.get("sensitivity", DEFAULTS["sensitivity"])
        ]
        threshold = max(float(params.get("min_importance", DEFAULTS["min_importance"])), floor)
        return candidate["importance"] >= threshold

    def param_schema(self) -> dict:
        return {
            "min_importance": {
                "type": "number",
                "required": False,
                "label": "Minimum importance (0-100, default 40)",
            },
            "sensitivity": {
                "type": "text",
                "required": False,
                "label": "Sensitivity: critical | critical-and-high (default)",
            },
        }
