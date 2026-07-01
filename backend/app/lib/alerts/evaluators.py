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
