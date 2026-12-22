"""Tests for Step 5: Alert→Agent dispatch, Companion Inbox, Desk Pulse, 24/7 news, and Signal Outcomes."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.lib.alerts.dispatch import dispatch_triggered_alert
from app.lib.alerts.evaluation import evaluate_alerts
from app.lib.alerts.service import create_alert
from app.lib.briefing.outcomes import evaluate_signal_outcomes
from app.models.briefing import BriefingRun, Signal
from app.models.calendar_event import CalendarEvent
from app.models.inbox_item import InboxItem
from app.models.pending_action import PendingAction
from app.models.user import User
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem
from app.routes import inbox as inbox_routes
from app.routes.auth import get_current_user


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    user = User(id=1, email="local@nirvana.app", password_hash="x")
    session.add(user)
    session.commit()
    yield session
    session.close()


def test_alert_dispatch_records_inbox_and_runs_investigation(db):
    alert = create_alert(
        db,
        user_id=1,
        symbol="NVDA",
        condition_type="price_below",
        params={"threshold": 120.0},
        message="NVDA broke 120",
        on_trigger="investigate",
        on_trigger_prompt="Check datacenter demand headlines.",
    )
    events = evaluate_alerts(
        db,
        quote_fn=lambda s: {"data": {"price": 115.0}},
        now=datetime(2026, 7, 10, 15, 0, tzinfo=timezone.utc),
    )
    assert len(events) == 1
    assert events[0]["on_trigger"] == "investigate"

    async def fake_turn(db_arg, uid, cid, prompt):
        assert "Check datacenter demand headlines." in prompt
        return {"content": "NVDA slipped 4% on broader semis rotation.", "error": None}

    with (
        patch("app.lib.alerts.dispatch._run_investigation_turn", side_effect=fake_turn),
        patch("app.database.SessionLocal", return_value=db),
        patch.object(db, "close"),
    ):
        dispatch_triggered_alert(events[0], db=db, background=False)

    items = db.query(InboxItem).order_by(InboxItem.id.asc()).all()
    assert [i.kind for i in items] == ["alert_triggered", "alert_investigation"]
    assert items[1].conversation_id is not None
    assert "semis rotation" in items[1].summary
    assert items[0].alert_id == alert.id


def test_evaluate_alerts_only_news_skips_price_alerts(db):
    create_alert(
        db,
        user_id=1,
        symbol="AAPL",
        condition_type="price_above",
        params={"threshold": 100.0},
    )
    create_alert(
        db,
        user_id=1,
        symbol="NVDA",
        condition_type="news_breaking",
        params={"min_importance": 40},
    )
    events = evaluate_alerts(
        db,
        quote_fn=lambda s: {"data": {"price": 500.0}},
        breaking_snapshot_fn=lambda a: {
            "breaking": {"title": "NVDA launches next-gen chip", "importance": 85},
            "guid_hash": "abc123",
        },
        only_news=True,
    )
    assert len(events) == 1
    assert events[0]["symbol"] == "NVDA"
    assert events[0]["condition_type"] == "news_breaking"


def test_signal_outcomes_scores_mature_signals_and_posts_inbox_review(db):
    run = BriefingRun(
        user_id=1,
        run_date=date(2026, 7, 1),
        status="completed",
    )
    db.add(run)
    db.flush()
    sig = Signal(
        user_id=1,
        run_id=run.id,
        run_date=date(2026, 7, 1),
        subject="AAPL",
        subject_type="symbol",
        signal_type="earnings",
        evidence="Strong services growth",
        source_name="Reuters",
        score=82,
        included_in_briefing=True,
    )
    db.add(sig)
    db.commit()

    def fake_history(sym):
        return {
            "data": [
                {"date": "2026-07-01", "close": 200.0},
                {"date": "2026-07-08", "close": 210.0},
            ]
        }

    stats = evaluate_signal_outcomes(
        db, today=date(2026, 7, 10), lookback_days=7, history_fn=fake_history
    )
    assert stats["evaluated"] == 1
    assert stats["avg_return_pct"] == 5.0

    db.refresh(sig)
    assert sig.outcome_score == 5.0
    assert "+5.00%" in sig.outcome_note

    review = db.query(InboxItem).filter_by(kind="outcome_review").one()
    assert "+5.00%" in review.summary


def test_inbox_and_desk_pulse_routes(db):
    wl = Watchlist(user_id=1, name="Core")
    db.add(wl)
    db.flush()
    db.add(WatchlistItem(watchlist_id=wl.id, symbol="NVDA"))
    db.add(
        CalendarEvent(
            event_date=date.today() + timedelta(days=2),
            event_type="earnings",
            title="NVDA Earnings",
            ticker="NVDA",
            importance="high",
            source="yfinance",
        )
    )
    db.add(
        InboxItem(
            user_id=1,
            kind="briefing_ready",
            title="Daily Briefing Ready",
            summary="3 signals",
            view_slug="daily-briefing",
        )
    )
    db.add(
        PendingAction(
            user_id=1,
            conversation_id=1,
            action_type="watchlist",
            status="pending",
        )
    )
    db.commit()

    app = FastAPI()
    app.include_router(inbox_routes.router, prefix="/api/inbox")
    user = db.query(User).filter_by(id=1).one()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    client = TestClient(app)

    pulse = client.get("/api/inbox/pulse")
    assert pulse.status_code == 200
    body = pulse.json()
    assert body["unread_count"] == 1
    assert body["pending_actions_count"] == 1
    assert len(body["upcoming_events"]) == 1
    assert body["upcoming_events"][0]["ticker"] == "NVDA"
    assert len(body["inbox"]) == 1

    item_id = body["inbox"][0]["id"]
    marked = client.patch(f"/api/inbox/{item_id}", json={"status": "read"})
    assert marked.status_code == 200
    assert marked.json()["status"] == "read"

    after = client.get("/api/inbox")
    assert after.json()["unread_count"] == 0

    # Snooze for 4 hours removes item from active feed & pulse
    snoozed = client.patch(
        f"/api/inbox/{item_id}", json={"status": "snoozed", "snooze_hours": 4}
    )
    assert snoozed.status_code == 200
    assert snoozed.json()["status"] == "snoozed"
    assert snoozed.json()["snoozed_until"] is not None

    pulse_while_snoozed = client.get("/api/inbox/pulse").json()
    assert pulse_while_snoozed["snoozed_count"] == 1
    assert len(pulse_while_snoozed["inbox"]) == 0

    # Expired snooze automatically resurfaces as unread
    past_dt = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    client.patch(
        f"/api/inbox/{item_id}",
        json={"status": "snoozed", "snoozed_until": past_dt},
    )
    pulse_resurfaced = client.get("/api/inbox/pulse").json()
    assert pulse_resurfaced["snoozed_count"] == 0
    assert pulse_resurfaced["unread_count"] == 1
    assert len(pulse_resurfaced["inbox"]) == 1
    assert pulse_resurfaced["inbox"][0]["status"] == "unread"


def test_briefing_outcomes_endpoint_and_pulse_summary(db):
    from app.routes import briefing as briefing_routes

    run = BriefingRun(user_id=1, run_date=date(2026, 7, 1), status="completed")
    db.add(run)
    db.flush()
    db.add_all(
        [
            Signal(
                user_id=1,
                run_id=run.id,
                run_date=date(2026, 7, 1),
                subject="NVDA",
                subject_type="symbol",
                signal_type="earnings",
                evidence="Datacenter beat",
                score=88,
                recommended_move="review-position",
                included_in_briefing=True,
                outcome_score=6.4,
                outcome_note="7d move +6.40% ($120.00 → $127.68)",
            ),
            Signal(
                user_id=1,
                run_id=run.id,
                run_date=date(2026, 7, 1),
                subject="INTC",
                subject_type="symbol",
                signal_type="guidance",
                evidence="Foundry margin pressure",
                score=65,
                recommended_move="watch",
                included_in_briefing=True,
                outcome_score=-2.4,
                outcome_note="7d move -2.40% ($30.00 → $29.28)",
            ),
            Signal(
                user_id=1,
                run_id=run.id,
                run_date=date.today(),
                subject="AAPL",
                subject_type="symbol",
                signal_type="product",
                evidence="New cycle",
                score=75,
                included_in_briefing=True,
            ),
        ]
    )
    db.commit()

    app = FastAPI()
    app.include_router(briefing_routes.router, prefix="/api/briefing")
    app.include_router(inbox_routes.router, prefix="/api/inbox")
    user = db.query(User).filter_by(id=1).one()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user

    client = TestClient(app)

    res = client.get("/api/briefing/outcomes")
    assert res.status_code == 200
    data = res.json()
    assert data["scored_count"] == 2
    assert data["pending_count"] == 1
    assert data["hit_rate_pct"] == 50.0
    assert data["avg_return_pct"] == 2.0
    assert len(data["signals"]) == 3

    pulse = client.get("/api/inbox/pulse").json()
    assert pulse["outcomes"]["scored_count"] == 2
    assert pulse["outcomes"]["hit_rate_pct"] == 50.0
