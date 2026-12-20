"""Alert creation service (issue #79).

Single seam through which the agent's tools (``propose_action(create_alert)`` and
the ``create_monitor`` tool) persist :class:`~app.models.alert.Alert` rows. It
validates the condition against the evaluator registry before writing, so a bad
``condition_type`` or malformed ``params`` is rejected at creation rather than
silently sitting un-evaluable.
"""

from app.lib.alerts.registry import EvaluatorRegistry, build_alert_registry


class AlertNotFoundError(LookupError):
    """Raised when an alert id does not exist or is not owned by the caller."""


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


VALID_ON_TRIGGER = ("notify", "investigate", "run_workflow")


def _validate_on_trigger(
    on_trigger: str | None,
    on_trigger_view_slug: str | None = None,
) -> str:
    mode = (on_trigger or "notify").strip().lower()
    if mode not in VALID_ON_TRIGGER:
        raise ValueError(
            f"on_trigger must be one of {', '.join(VALID_ON_TRIGGER)} (got {on_trigger!r})"
        )
    if mode == "run_workflow" and not (on_trigger_view_slug or "").strip():
        raise ValueError("on_trigger='run_workflow' requires on_trigger_view_slug")
    return mode


def create_alert(
    db,
    *,
    user_id: int,
    symbol: str,
    condition_type: str | None,
    params: dict,
    repeat: bool = False,
    message: str | None = None,
    on_trigger: str | None = "notify",
    on_trigger_prompt: str | None = None,
    on_trigger_view_slug: str | None = None,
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
    trigger_mode = _validate_on_trigger(on_trigger, on_trigger_view_slug)

    normalized_symbol = symbol.upper()

    alert = Alert(
        user_id=user_id,
        symbol=normalized_symbol,
        condition_type=condition_type,
        params=params,
        repeat=repeat,
        status="armed",
        message=message,
        on_trigger=trigger_mode,
        on_trigger_prompt=(on_trigger_prompt or "").strip() or None,
        on_trigger_view_slug=(on_trigger_view_slug or "").strip() or None,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def list_alerts(db, *, user_id: int):
    """Return the caller's alerts, newest first. Never leaks other users' rows."""
    from app.models.alert import Alert

    return (
        db.query(Alert)
        .filter(Alert.user_id == user_id)
        .order_by(Alert.created_at.desc(), Alert.id.desc())
        .all()
    )


def _owned_alert(db, *, user_id: int, alert_id: int):
    """Fetch an alert scoped to ``user_id`` or raise ``AlertNotFoundError``."""
    from app.models.alert import Alert

    alert = (
        db.query(Alert).filter(Alert.id == alert_id, Alert.user_id == user_id).first()
    )
    if alert is None:
        raise AlertNotFoundError(alert_id)
    return alert


# Sentinel so ``None`` can be a real update value distinct from "leave untouched".
_UNSET = object()


def update_alert(
    db,
    *,
    user_id: int,
    alert_id: int,
    params=_UNSET,
    message=_UNSET,
    repeat=_UNSET,
    rearm: bool = False,
    disable: bool = False,
    on_trigger=_UNSET,
    on_trigger_prompt=_UNSET,
    on_trigger_view_slug=_UNSET,
    registry: EvaluatorRegistry | None = None,
):
    """Edit an owned alert's ``params``/``message``/``repeat``/``on_trigger``
    and/or re-arm or disable it.

    Only the fields passed are touched (``_UNSET`` sentinel). New ``params`` are
    re-validated against the row's evaluator before persisting. ``rearm=True``
    resets a ``triggered`` or ``disabled`` alert back to ``armed``;
    ``disable=True`` pauses it as ``disabled``.
    """
    alert = _owned_alert(db, user_id=user_id, alert_id=alert_id)

    if params is not _UNSET:
        registry = registry or build_alert_registry()
        evaluator = registry.resolve(alert.condition_type)
        evaluator.validate(params)
        alert.params = params
    if message is not _UNSET:
        alert.message = message
    if repeat is not _UNSET:
        alert.repeat = bool(repeat)
    if on_trigger is not _UNSET or on_trigger_view_slug is not _UNSET:
        next_mode = alert.on_trigger if on_trigger is _UNSET else on_trigger
        next_slug = (
            alert.on_trigger_view_slug
            if on_trigger_view_slug is _UNSET
            else on_trigger_view_slug
        )
        alert.on_trigger = _validate_on_trigger(next_mode, next_slug)
        alert.on_trigger_view_slug = (next_slug or "").strip() or None
    if on_trigger_prompt is not _UNSET:
        alert.on_trigger_prompt = (on_trigger_prompt or "").strip() or None
    if disable:
        alert.status = "disabled"
    elif rearm:
        alert.status = "armed"

    db.commit()
    db.refresh(alert)
    return alert


def delete_alert(db, *, user_id: int, alert_id: int) -> None:
    """Delete an owned alert. Raises ``AlertNotFoundError`` if not found/owned."""
    alert = _owned_alert(db, user_id=user_id, alert_id=alert_id)
    db.delete(alert)
    db.commit()
