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


def _build_event(alert, price: float | None, when: datetime) -> dict:
    """Shape a trigger event for the notification & autonomous dispatch layer."""
    return {
        "alert_id": alert.id,
        "user_id": alert.user_id,
        "symbol": alert.symbol,
        "condition_type": alert.condition_type,
        "params": alert.params,
        "price": price,
        "message": alert.message,
        "on_trigger": getattr(alert, "on_trigger", None) or "notify",
        "on_trigger_prompt": getattr(alert, "on_trigger_prompt", None),
        "on_trigger_view_slug": getattr(alert, "on_trigger_view_slug", None),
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
    breaking_snapshot_fn=None,
    only_news: bool = False,
) -> list[dict]:
    """Evaluate armed alerts against live market data / breaking news.

    Args:
        db: an open SQLAlchemy session.
        quote_fn: ``symbol -> market_data envelope`` (``{"data": {"price": ...}}``).
        now: clock injection (defaults to UTC now).
        cooldown: minimum gap between repeat-alert fires.
        registry: evaluator registry (defaults to the built-in registry).
        emit: optional callback invoked with each trigger event dict.
        breaking_snapshot_fn: ``alert -> {"breaking": candidate | None,
            "guid_hash": str | None}`` for ``news_breaking`` alerts (defaults to
            refreshing feeds once per run, then ``news_gating.breaking_snapshot``).
        only_news: evaluate only ``news_breaking`` alerts — used by the 24/7
            breaking-news check so news alerts stay active after hours and on
            weekends while price alerts follow market hours.
    """
    from app.models.alert import Alert

    now = now or datetime.now(timezone.utc)
    registry = registry or build_alert_registry()

    armed = db.query(Alert).filter(Alert.status == "armed").all()
    if only_news:
        armed = [a for a in armed if a.condition_type == "news_breaking"]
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
        if alert.condition_type == "news_breaking":
            if breaking_snapshot_fn is None:
                # Fetch feeds once per run, only when a news alert is armed.
                from app.lib.alerts import news_gating

                news_gating.refresh_breaking_news(
                    db,
                    {a.user_id for a in armed if a.condition_type == "news_breaking"},
                )
                breaking_snapshot_fn = lambda a: news_gating.breaking_snapshot(  # noqa: E731
                    db, a, now
                )
            snapshot = breaking_snapshot_fn(alert)
            price = None
        else:
            price = price_for(alert.symbol)
            if price is None:
                logger.warning("Alert eval: no price for %s, skipping", alert.symbol)
                continue
            snapshot = {"price": price}

        try:
            tripped = registry.evaluate(
                alert.condition_type, alert.params or {}, snapshot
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
        if snapshot.get("breaking"):
            from app.lib.alerts.news_gating import record_fired

            record_fired(alert, snapshot["guid_hash"])
            event["breaking"] = snapshot["breaking"]
        events.append(event)
        if emit is not None:
            emit(event)

    db.commit()
    return events


def run_alert_evaluation(only_news: bool = False) -> None:
    """Scheduler entrypoint: evaluate alerts against live market data.

    Wires ``dispatch_triggered_alert`` as the ``emit`` hook so every tripped
    alert lands in the persistent Companion Inbox and optionally triggers an
    autonomous agent investigation or workflow refresh.
    """
    try:
        from app.database import SessionLocal
        from app.lib import market_data
        from app.lib.alerts.dispatch import dispatch_triggered_alert

        db = SessionLocal()
        try:
            events = evaluate_alerts(
                db,
                quote_fn=market_data.get_quote,
                only_news=only_news,
                emit=dispatch_triggered_alert,
            )
            if events:
                logger.info("Alert eval: %d alert(s) triggered", len(events))
        finally:
            db.close()
    except Exception:
        logger.exception("Scheduler: run_alert_evaluation job failed")
