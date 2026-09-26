"""Extensible evaluator registry for the alert / monitor harness (issue #77).

Mirrors ``build_builtin_registry()`` in the agent harness: a registry assembled
once at startup, holding one :class:`Evaluator` per ``condition_type``. Each
evaluator owns the contract for its kind of alert — it validates the
``params`` blob persisted on the :class:`~app.models.alert.Alert` row and decides
whether a market snapshot trips the condition.

Decoupling the condition from the schema is the point: a new alert kind ships by
registering an evaluator, never by migrating the ``alerts`` table. The
``params`` JSON column carries whatever the evaluator needs.
"""

from abc import ABC, abstractmethod


class UnknownConditionError(KeyError):
    """Raised when a ``condition_type`` has no registered evaluator."""


class Evaluator(ABC):
    """Contract for one alert condition kind.

    Subclasses set the class attribute ``condition_type`` and implement
    ``validate`` (raise on bad params) and ``evaluate`` (snapshot → bool).
    """

    #: Unique key matching ``Alert.condition_type``; set by each subclass.
    condition_type: str = ""
    #: Human-readable name for the create-alert dropdown; defaults to the key.
    label: str = ""

    @abstractmethod
    def validate(self, params: dict) -> None:
        """Raise ``ValueError`` if ``params`` is malformed for this condition."""

    @abstractmethod
    def evaluate(self, params: dict, snapshot: dict) -> bool:
        """Return True if ``snapshot`` trips the condition given ``params``."""

    def param_schema(self) -> dict:
        """Describe this condition's ``params`` for the create-alert UI.

        Returns a ``{name: {"type", "required", "label", ...}}`` descriptor the
        dashboard renders into form inputs. Evaluators with no params keep the
        default empty schema; the schema is advisory for the UI — ``validate``
        remains the source of truth on write.
        """
        return {}


class EvaluatorRegistry:
    """A mutable pool of evaluators keyed by ``condition_type``."""

    def __init__(self) -> None:
        self._evaluators: dict[str, Evaluator] = {}

    def register(self, evaluator: Evaluator) -> None:
        key = evaluator.condition_type
        if not key:
            raise ValueError("Evaluator must declare a non-empty condition_type")
        if key in self._evaluators:
            raise ValueError(f"Evaluator '{key}' already registered")
        self._evaluators[key] = evaluator

    def resolve(self, condition_type: str) -> Evaluator:
        try:
            return self._evaluators[condition_type]
        except KeyError:
            raise UnknownConditionError(condition_type) from None

    def evaluate(self, condition_type: str, params: dict, snapshot: dict) -> bool:
        return self.resolve(condition_type).evaluate(params, snapshot)

    def condition_types(self) -> list[str]:
        return list(self._evaluators)

    def describe(self) -> list[dict]:
        """List registered conditions with labels + param schemas for the UI.

        Feeds ``GET /api/alerts/conditions``: one entry per evaluator giving the
        ``condition_type``, a display ``label``, and its ``param_schema()`` so the
        dashboard can build a registry-driven dropdown + param inputs.
        """
        return [
            {
                "condition_type": ev.condition_type,
                "label": ev.label or ev.condition_type,
                "param_schema": ev.param_schema(),
            }
            for ev in self._evaluators.values()
        ]


def build_alert_registry() -> EvaluatorRegistry:
    """Build the registry with the MVP built-in evaluators registered."""
    from app.lib.alerts.evaluators import (
        ArbitrageOpportunityEvaluator,
        NewsBreakingEvaluator,
        PriceAboveEvaluator,
        PriceBelowEvaluator,
    )

    registry = EvaluatorRegistry()
    registry.register(PriceAboveEvaluator())
    registry.register(PriceBelowEvaluator())
    registry.register(ArbitrageOpportunityEvaluator())
    registry.register(NewsBreakingEvaluator())
    return registry
