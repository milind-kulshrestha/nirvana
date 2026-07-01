"""Tests for the extensible alert evaluator registry (issue #77).

The registry mirrors ``build_builtin_registry()``: each evaluator declares its
``condition_type``, validates its ``params``, and decides triggered/not given a
market snapshot. Adding a new alert kind must require *no* schema change — only
registering an evaluator.
"""

import pytest

from app.lib.alerts.registry import (
    Evaluator,
    EvaluatorRegistry,
    UnknownConditionError,
    build_alert_registry,
)


# --- the MVP built-in registry -------------------------------------------------


@pytest.fixture
def registry():
    return build_alert_registry()


def test_resolves_price_above(registry):
    ev = registry.resolve("price_above")
    assert ev.condition_type == "price_above"


def test_resolves_price_below(registry):
    ev = registry.resolve("price_below")
    assert ev.condition_type == "price_below"


def test_rejects_unknown_condition_type(registry):
    with pytest.raises(UnknownConditionError):
        registry.resolve("phase_of_the_moon")


def test_price_above_triggers_when_price_exceeds_threshold(registry):
    assert registry.evaluate("price_above", {"threshold": 200.0}, {"price": 201.0})
    assert not registry.evaluate("price_above", {"threshold": 200.0}, {"price": 199.0})


def test_price_below_triggers_when_price_under_threshold(registry):
    assert registry.evaluate("price_below", {"threshold": 200.0}, {"price": 199.0})
    assert not registry.evaluate("price_below", {"threshold": 200.0}, {"price": 201.0})


def test_evaluate_unknown_condition_raises(registry):
    with pytest.raises(UnknownConditionError):
        registry.evaluate("nope", {}, {"price": 1.0})


def test_validate_rejects_missing_threshold(registry):
    ev = registry.resolve("price_above")
    with pytest.raises(ValueError):
        ev.validate({})


def test_validate_accepts_valid_params(registry):
    ev = registry.resolve("price_above")
    ev.validate({"threshold": 200.0})  # no raise


# --- extensibility: a new condition needs no schema change ---------------------


def test_registering_new_evaluator_needs_no_schema_change():
    """Prove an arbitrary new condition slots in via registration alone."""

    class AlwaysTriggers(Evaluator):
        condition_type = "always"

        def validate(self, params):
            pass

        def evaluate(self, params, snapshot):
            return True

    reg = build_alert_registry()
    reg.register(AlwaysTriggers())

    assert reg.resolve("always").condition_type == "always"
    assert reg.evaluate("always", {}, {"price": 0.0}) is True
    # built-ins still resolve alongside the newcomer
    assert reg.resolve("price_above") is not None


def test_duplicate_registration_rejected():
    reg = build_alert_registry()
    with pytest.raises(ValueError):

        class DupAbove(Evaluator):
            condition_type = "price_above"

            def validate(self, params):
                pass

            def evaluate(self, params, snapshot):
                return False

        reg.register(DupAbove())
