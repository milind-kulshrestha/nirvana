"""Tests for the alert evaluation job (issue #78).

Drives ``evaluate_alerts`` with a stubbed price feed (no real provider calls) and
an injected clock, covering above/below triggers, one-shot terminal state, and
repeat-cooldown re-firing.
"""

import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.alerts.evaluation import evaluate_alerts
from app.models.alert import Alert
from app.models.user import User


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


def _quote_feed(prices: dict):
    """Build a quote_fn returning market_data-shaped envelopes from a price map."""

    def quote_fn(symbol: str) -> dict:
        return {
            "data": {"price": prices[symbol.upper()]},
            "meta": {"error_class": None},
        }

    return quote_fn


def _arm(db, **kwargs):
    defaults = dict(
        user_id=1,
        symbol="AAPL",
        condition_type="price_above",
        params={"threshold": 200.0},
        status="armed",
    )
    defaults.update(kwargs)
    alert = Alert(**defaults)
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def test_one_shot_above_triggers_once(db):
    alert = _arm(db, condition_type="price_above", params={"threshold": 200.0})
    now = datetime.datetime(2026, 6, 28, 12, 0, 0)

    events = evaluate_alerts(db, quote_fn=_quote_feed({"AAPL": 201.0}), now=now)

    assert len(events) == 1
    assert events[0]["alert_id"] == alert.id
    assert events[0]["price"] == 201.0
    db.refresh(alert)
    assert alert.status == "triggered"
    assert alert.last_triggered_at == now

    # A second tick must not re-fire a one-shot alert.
    events2 = evaluate_alerts(
        db, quote_fn=_quote_feed({"AAPL": 250.0}), now=now + datetime.timedelta(hours=2)
    )
    assert events2 == []


def test_below_triggers(db):
    _arm(db, condition_type="price_below", params={"threshold": 200.0})
    events = evaluate_alerts(db, quote_fn=_quote_feed({"AAPL": 199.0}))
    assert len(events) == 1


def test_no_trigger_when_threshold_not_crossed(db):
    alert = _arm(db, condition_type="price_above", params={"threshold": 200.0})
    events = evaluate_alerts(db, quote_fn=_quote_feed({"AAPL": 199.0}))
    assert events == []
    db.refresh(alert)
    assert alert.status == "armed"
    assert alert.last_triggered_at is None


def test_repeat_stays_armed_and_honors_cooldown(db):
    alert = _arm(
        db,
        condition_type="price_above",
        params={"threshold": 200.0},
        repeat=True,
    )
    cooldown = datetime.timedelta(minutes=60)
    t0 = datetime.datetime(2026, 6, 28, 12, 0, 0)

    events = evaluate_alerts(
        db, quote_fn=_quote_feed({"AAPL": 201.0}), now=t0, cooldown=cooldown
    )
    assert len(events) == 1
    db.refresh(alert)
    assert alert.status == "armed"  # repeat re-arms
    assert alert.last_triggered_at == t0

    # Still above, but within cooldown → no re-fire.
    events_within = evaluate_alerts(
        db,
        quote_fn=_quote_feed({"AAPL": 205.0}),
        now=t0 + datetime.timedelta(minutes=30),
        cooldown=cooldown,
    )
    assert events_within == []

    # Past cooldown → fires again.
    t1 = t0 + datetime.timedelta(minutes=61)
    events_after = evaluate_alerts(
        db, quote_fn=_quote_feed({"AAPL": 205.0}), now=t1, cooldown=cooldown
    )
    assert len(events_after) == 1
    db.refresh(alert)
    assert alert.last_triggered_at == t1


def test_disabled_alerts_are_not_evaluated(db):
    _arm(db, status="disabled", params={"threshold": 200.0})
    events = evaluate_alerts(db, quote_fn=_quote_feed({"AAPL": 999.0}))
    assert events == []


def test_provider_failure_skips_alert(db):
    _arm(db, params={"threshold": 200.0})

    def failing_quote(symbol):
        return {"data": None, "meta": {"error_class": "ProviderError"}}

    events = evaluate_alerts(db, quote_fn=failing_quote)
    assert events == []


def test_one_symbol_fetched_once_for_multiple_alerts(db):
    _arm(db, condition_type="price_above", params={"threshold": 100.0})
    _arm(db, condition_type="price_below", params={"threshold": 300.0})
    calls = []

    def counting_quote(symbol):
        calls.append(symbol.upper())
        return {"data": {"price": 200.0}, "meta": {"error_class": None}}

    events = evaluate_alerts(db, quote_fn=counting_quote)
    assert len(events) == 2  # both conditions trip at price 200
    assert calls == ["AAPL"]  # symbol fetched exactly once


def test_emit_callback_receives_events(db):
    _arm(db, params={"threshold": 200.0})
    sink = []
    evaluate_alerts(db, quote_fn=_quote_feed({"AAPL": 201.0}), emit=sink.append)
    assert len(sink) == 1
    assert sink[0]["symbol"] == "AAPL"
