"""Alert creation service (issue #79).

Single seam through which the agent's tools (``propose_action(create_alert)`` and
the ``create_monitor`` tool) persist :class:`~app.models.alert.Alert` rows. It
validates the condition against the evaluator registry before writing, so a bad
``condition_type`` or malformed ``params`` is rejected at creation rather than
silently sitting un-evaluable.
"""

from app.lib.alerts.registry import EvaluatorRegistry, build_alert_registry

# Agent-facing shorthand → registry condition_type.
_CONDITION_ALIASES = {
    "above": "price_above",
    "below": "price_below",
}


def normalize_alert_payload(payload: dict) -> dict:
    """Map a freeform agent payload to ``create_alert`` kwargs.

    Accepts both the ``create_monitor`` contract (``condition`` above/below +
    ``threshold``) and an explicit ``condition_type`` + ``params`` shape.
    """
    condition_type = payload.get("condition_type")
    if not condition_type:
        condition_type = _CONDITION_ALIASES.get(payload.get("condition"))

    params = payload.get("params")
    if params is None and payload.get("threshold") is not None:
        params = {"threshold": payload["threshold"]}

    return {
        "symbol": payload.get("symbol"),
        "condition_type": condition_type,
        "params": params or {},
        "repeat": bool(payload.get("repeat", False)),
        "message": payload.get("message"),
    }


def create_alert(
    db,
    *,
    user_id: int,
    symbol: str,
    condition_type: str | None,
    params: dict,
    repeat: bool = False,
    message: str | None = None,
    registry: EvaluatorRegistry | None = None,
):
    """Validate and persist a single :class:`Alert`. Returns the saved row.

    Raises ``UnknownConditionError`` for an unregistered ``condition_type`` and
    ``ValueError`` for missing/malformed inputs.
    """
    from app.models.alert import Alert

    if not symbol:
        raise ValueError("alert requires a symbol")
    if not condition_type:
        raise ValueError("alert requires a condition_type")

    registry = registry or build_alert_registry()
    evaluator = registry.resolve(condition_type)  # UnknownConditionError if absent
    evaluator.validate(params)  # ValueError on malformed params

    alert = Alert(
        user_id=user_id,
        symbol=symbol.upper(),
        condition_type=condition_type,
        params=params,
        repeat=repeat,
        status="armed",
        message=message,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert
