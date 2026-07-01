"""Alert evaluation job (issue #78).

Iterates ``armed`` alerts, fetches each symbol's price once via the
``market_data.*`` envelope API, and evaluates through the Foundation evaluator
registry (``app.lib.alerts.registry``). On a trip:

- **one-shot** (``repeat=False``) → terminal ``status="triggered"`` (the loader
  only picks ``armed`` rows, so it never fires again);
- **repeat** (``repeat=True``) → stays ``armed`` but honors a cooldown so it
  re-fires at most once per cooldown window.

``evaluate_alerts`` is the pure, dependency-injected core (session + quote feed +
clock), kept testable with a stubbed price feed. ``run_alert_evaluation`` is the
scheduler entrypoint that wires it to ``SessionLocal`` + ``market_data`` and
swallows failures so a flaky upstream can't kill the scheduler thread.
"""

import logging
from datetime import datetime, timedelta, timezone

from app.lib.alerts.registry import EvaluatorRegistry, build_alert_registry

logger = logging.getLogger(__name__)

# Default cooldown for repeat alerts — re-fire at most once per window.
REPEAT_COOLDOWN = timedelta(minutes=60)


def _build_event(alert, price: float, when: datetime) -> dict:
    """Shape a trigger event for the notification layer (#80) to consume."""
    return {
        "alert_id": alert.id,
        "user_id": alert.user_id,
        "symbol": alert.symbol,
        "condition_type": alert.condition_type,
        "params": alert.params,
        "price": price,
        "message": alert.message,
        "triggered_at": when.isoformat(),
    }


def evaluate_alerts(
    db,
    *,
    quote_fn,
    now: datetime | None = None,
    cooldown: timedelta = REPEAT_COOLDOWN,
    registry: EvaluatorRegistry | None = None,
    emit=None,
) -> list[dict]:
    """Evaluate every armed alert against the latest price; return trigger events.

    Args:
        db: an open SQLAlchemy session.
        quote_fn: ``symbol -> market_data envelope`` (``{"data": {"price": ...}}``).
        now: clock injection (defaults to UTC now).
        cooldown: minimum gap between repeat-alert fires.
        registry: evaluator registry (defaults to the MVP built-in registry).
        emit: optional callback invoked with each trigger event dict.
    """
    from app.models.alert import Alert

    now = now or datetime.now(timezone.utc)
    registry = registry or build_alert_registry()

    armed = db.query(Alert).filter(Alert.status == "armed").all()
    if not armed:
        return []

    # Fetch each distinct symbol's price once per run.
    price_cache: dict[str, float | None] = {}

    def price_for(symbol: str) -> float | None:
        key = symbol.upper()
        if key not in price_cache:
            env = quote_fn(key)
            data = env.get("data") if env else None
            price_cache[key] = data.get("price") if data else None
        return price_cache[key]

    events: list[dict] = []
    for alert in armed:
        price = price_for(alert.symbol)
        if price is None:
            logger.warning("Alert eval: no price for %s, skipping", alert.symbol)
            continue

        try:
            tripped = registry.evaluate(
                alert.condition_type, alert.params or {}, {"price": price}
            )
        except Exception:
            logger.warning(
                "Alert eval: evaluator failed for alert %s (%s)",
                alert.id,
                alert.condition_type,
            )
            continue

        if not tripped:
            continue

        # Repeat alerts respect the cooldown window.
        if alert.repeat and alert.last_triggered_at is not None:
            if now - alert.last_triggered_at < cooldown:
                continue

        alert.last_triggered_at = now
        alert.status = "armed" if alert.repeat else "triggered"

        event = _build_event(alert, price, now)
        events.append(event)
        if emit is not None:
            emit(event)

    db.commit()
    return events


def run_alert_evaluation() -> None:
    """Scheduler entrypoint: evaluate alerts against live market data.

    Runs in the scheduler's thread pool. All failures are swallowed so a flaky
    upstream can't crash the scheduler thread.
    """
    try:
        from app.database import SessionLocal
        from app.lib import market_data

        db = SessionLocal()
        try:
            events = evaluate_alerts(db, quote_fn=market_data.get_quote)
            if events:
                logger.info("Alert eval: %d alert(s) triggered", len(events))
        finally:
            db.close()
    except Exception:
        logger.exception("Scheduler: run_alert_evaluation job failed")
