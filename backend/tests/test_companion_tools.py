"""Tests for new companion tools and unified portfolio universe."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.agent.builtin_tools import build_builtin_registry
from app.lib.agent.permissions import Allow, Ask, resolve
from app.lib.agent.tool_protocol import ToolContext
from app.models.calendar_event import CalendarEvent
from app.models.portfolio_position import PortfolioPosition
from app.models.user import User
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    user = User(id=1, email="local@nirvana.app", password_hash="x")
    session.add(user)
    session.commit()
    yield session
    session.close()


@pytest.fixture
def ctx(db):
    return ToolContext(db=db, user_id=1, conversation_id=1)


def _env(data, symbol="NVDA"):
    return {
        "data": data,
        "meta": {
            "symbol": symbol,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "source": "yfinance",
            "ttl_seconds": 3600,
            "is_stale": False,
        },
    }


@pytest.mark.asyncio
async def test_stocks_fundamentals_earnings_insider_trades(ctx):
    reg = build_builtin_registry()
    stocks = reg.get("stocks")

    with (
        patch("app.lib.agent.builtin_tools.market_data.get_fundamentals", return_value=_env({"pe": 30.0})),
        patch("app.lib.agent.builtin_tools.market_data.get_earnings", return_value=_env([{"quarter": "Q1"}])),
        patch("app.lib.agent.builtin_tools.market_data.get_insider_trading", return_value=_env({"transactions": []})),
    ):
        r1 = await stocks.handler({"operation": "fundamentals", "symbol": "nvda"}, ctx)
        r2 = await stocks.handler({"operation": "earnings", "symbol": "nvda"}, ctx)
        r3 = await stocks.handler({"operation": "insider_trades", "symbol": "nvda"}, ctx)

    assert not r1.is_error and r1.output["data"]["pe"] == 30.0
    assert not r2.is_error and r2.output["data"] == [{"quarter": "Q1"}]
    assert not r3.is_error and r3.output["data"] == {"transactions": []}


@pytest.mark.asyncio
async def test_calendar_tool_filters_holdings_and_keeps_macro(db, ctx):
    wl = Watchlist(user_id=1, name="Core")
    db.add(wl)
    db.flush()
    db.add(WatchlistItem(watchlist_id=wl.id, symbol="AAPL"))
    db.add(
        PortfolioPosition(
            account_number="A1",
            symbol="NVDA",
            account_name="Brokerage",
            description="NVIDIA",
            position_type="EQUITY",
            quantity=10,
            avg_cost_basis=100,
            cost_basis_total=1000,
            broker_price=120,
            broker_price_change=2,
            current_value=1200,
            today_gain_loss_dollar=20,
            today_gain_loss_pct=1.7,
            total_gain_loss_dollar=200,
            total_gain_loss_pct=20,
            percent_of_account=100,
        )
    )
    tomorrow = date.today() + timedelta(days=1)
    db.add_all(
        [
            CalendarEvent(
                event_date=tomorrow,
                event_type="earnings",
                title="NVDA Earnings",
                ticker="NVDA",
                importance="high",
                source="yfinance",
            ),
            CalendarEvent(
                event_date=tomorrow,
                event_type="earnings",
                title="IBM Earnings",
                ticker="IBM",
                importance="medium",
                source="yfinance",
            ),
            CalendarEvent(
                event_date=tomorrow,
                event_type="macro",
                title="FOMC Rate Decision",
                ticker=None,
                importance="high",
                source="fred",
            ),
        ]
    )
    db.commit()

    reg = build_builtin_registry()
    cal = reg.get("calendar")
    assert isinstance(resolve(cal, {}, config={}), Allow)

    res = await cal.handler({"days_ahead": 7, "holdings_only": True}, ctx)
    assert not res.is_error
    titles = [e["title"] for e in res.output["events"]]
    assert "NVDA Earnings" in titles
    assert "FOMC Rate Decision" in titles
    assert "IBM Earnings" not in titles


@pytest.mark.asyncio
async def test_alerts_composite_full_lifecycle(ctx):
    reg = build_builtin_registry()
    alerts = reg.get("alerts")
    assert alerts is not None
    assert isinstance(resolve(alerts, {"operation": "list"}, config={}), Allow)
    assert isinstance(resolve(alerts, {"operation": "create"}, config={}), Ask)
    assert isinstance(resolve(alerts, {"operation": "delete"}, config={}), Ask)

    created = await alerts.handler(
        {
            "operation": "create",
            "symbol": "nvda",
            "condition_type": "price_below",
            "threshold": 115.0,
            "on_trigger": "investigate",
            "on_trigger_prompt": "Check semis news and guidance.",
        },
        ctx,
    )
    assert not created.is_error
    alert_id = created.output["id"]
    assert created.output["on_trigger"] == "investigate"

    listed = await alerts.handler({"operation": "list", "symbol": "NVDA"}, ctx)
    assert not listed.is_error and listed.output["count"] == 1

    disabled = await alerts.handler({"operation": "disable", "alert_id": alert_id}, ctx)
    assert not disabled.is_error and disabled.output["status"] == "disabled"

    rearmed = await alerts.handler({"operation": "rearm", "alert_id": alert_id}, ctx)
    assert not rearmed.is_error and rearmed.output["status"] == "armed"

    deleted = await alerts.handler({"operation": "delete", "alert_id": alert_id}, ctx)
    assert not deleted.is_error and deleted.output["status"] == "deleted"


@pytest.mark.asyncio
async def test_list_scheduled_jobs_tool(ctx):
    reg = build_builtin_registry()
    tool = reg.get("list_scheduled_jobs")
    assert tool is not None
    assert isinstance(resolve(tool, {}, config={}), Allow)
    res = await tool.handler({}, ctx)
    assert not res.is_error
    assert res.output["count"] >= 1
    ids = {j["id"] for j in res.output["jobs"]}
    assert "daily_briefing" in ids
    assert "evaluate_alerts" in ids


def test_scheduler_and_market_internals_include_portfolio_positions(db):
    from app.lib import market_internals, scheduler

    wl = Watchlist(user_id=1, name="Core")
    db.add(wl)
    db.flush()
    db.add(WatchlistItem(watchlist_id=wl.id, symbol="AAPL"))
    db.add_all(
        [
            PortfolioPosition(
                account_number="A1",
                symbol="NVDA",
                account_name="Brokerage",
                description="NVIDIA",
                position_type="EQUITY",
                quantity=10,
                avg_cost_basis=100,
                cost_basis_total=1000,
                broker_price=120,
                broker_price_change=2,
                current_value=1200,
                today_gain_loss_dollar=20,
                today_gain_loss_pct=1.7,
                total_gain_loss_dollar=200,
                total_gain_loss_pct=20,
                percent_of_account=80,
            ),
            PortfolioPosition(
                account_number="A1",
                symbol="SPAXX**",
                account_name="Brokerage",
                description="Cash",
                position_type="CASH",
                quantity=100,
                avg_cost_basis=1,
                cost_basis_total=100,
                broker_price=1,
                broker_price_change=0,
                current_value=100,
                today_gain_loss_dollar=0,
                today_gain_loss_pct=0,
                total_gain_loss_dollar=0,
                total_gain_loss_pct=0,
                percent_of_account=20,
            ),
        ]
    )
    db.commit()

    with patch("app.database.SessionLocal", return_value=db), patch.object(
        db, "close"
    ):
        tracked = scheduler._get_all_tracked_symbols()
    assert tracked == ["AAPL", "NVDA"]

    captured = {}

    def fake_compute(symbols, cache_key=None):
        captured["symbols"] = symbols
        return {"regime": "neutral", "score": 50, "components": []}

    with patch.object(market_internals, "compute_regime", side_effect=fake_compute):
        market_internals.regime_for_user(db, 1)
    assert captured["symbols"] == ["AAPL", "NVDA"]
