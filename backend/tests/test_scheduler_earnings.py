"""Post-earnings summary scheduler job (issue #156).

At 10 PM ET on weekdays the scheduler queries the calendar for earnings that
happened today and fires one headless earnings-summary run per symbol, which
saves a ``earnings-{SYMBOL}-{DATE}`` view. Tests fake the calendar query and the
headless runner — what's under test is the wiring, not LiteLLM or the DB fetch.
"""

from __future__ import annotations

import datetime

from app.lib import scheduler as scheduler_module


def test_earnings_summary_job_registered_at_10pm_et():
    job = scheduler_module.scheduler.get_job("earnings_summary")
    assert job is not None
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["hour"] == "22"
    assert fields["minute"] == "0"
    assert fields["day_of_week"] == "mon-fri"
    assert str(job.trigger.timezone) == "America/New_York"


def test_job_is_noop_when_no_earnings_today(monkeypatch):
    ran: list[str] = []

    monkeypatch.setattr(scheduler_module, "_earnings_symbols_today", lambda: [])
    monkeypatch.setattr(
        "app.lib.views_runner.run_earnings_summary",
        lambda symbol, event_date, **_: ran.append(symbol),
    )

    scheduler_module.run_earnings_summaries_job()
    assert ran == []


def test_job_fires_one_run_per_symbol(monkeypatch):
    ran: list[str] = []

    monkeypatch.setattr(
        scheduler_module, "_earnings_symbols_today", lambda: ["AAPL", "MSFT"]
    )
    monkeypatch.setattr(
        "app.lib.views_runner.run_earnings_summary",
        lambda symbol, event_date, **_: ran.append(symbol),
    )

    scheduler_module.run_earnings_summaries_job()
    assert ran == ["AAPL", "MSFT"]


def test_job_swallows_per_symbol_errors(monkeypatch):
    ran: list[str] = []

    def runner(symbol, event_date, **_):
        if symbol == "AAPL":
            raise RuntimeError("agent turn crashed")
        ran.append(symbol)

    monkeypatch.setattr(
        scheduler_module, "_earnings_symbols_today", lambda: ["AAPL", "MSFT"]
    )
    monkeypatch.setattr("app.lib.views_runner.run_earnings_summary", runner)

    # One bad symbol must not stop the rest, and must not crash the job.
    scheduler_module.run_earnings_summaries_job()
    assert ran == ["MSFT"]


def test_earnings_symbols_today_queries_calendar(monkeypatch):
    """The DB helper returns distinct tickers for today's earnings only."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base
    from app.models.calendar_event import CalendarEvent

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    today = datetime.date(2026, 7, 17)
    yesterday = today - datetime.timedelta(days=1)
    rows = [
        CalendarEvent(
            event_type="earnings",
            title="AAPL earnings",
            event_date=today,
            ticker="AAPL",
            source="yfinance",
        ),
        # duplicate ticker same day -> deduped
        CalendarEvent(
            event_type="earnings",
            title="AAPL earnings AMC",
            event_date=today,
            ticker="AAPL",
            source="nasdaq",
        ),
        CalendarEvent(
            event_type="earnings",
            title="MSFT earnings",
            event_date=today,
            ticker="MSFT",
            source="yfinance",
        ),
        # wrong day -> excluded
        CalendarEvent(
            event_type="earnings",
            title="NVDA earnings",
            event_date=yesterday,
            ticker="NVDA",
            source="yfinance",
        ),
        # wrong type -> excluded
        CalendarEvent(
            event_type="dividend",
            title="KO dividend",
            event_date=today,
            ticker="KO",
            source="nasdaq",
        ),
    ]
    session.add_all(rows)
    session.commit()

    monkeypatch.setattr("app.database.SessionLocal", Session)
    monkeypatch.setattr(scheduler_module, "_today_et", lambda: today)

    symbols = scheduler_module._earnings_symbols_today()
    assert sorted(symbols) == ["AAPL", "MSFT"]
