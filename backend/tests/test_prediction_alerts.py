"""Prediction-market alerts: prefixed-symbol dispatch, arbitrage evaluator,
symbol-case preservation, widened symbol column, hourly scheduler job (#142)."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.alerts.evaluation import evaluate_alerts
from app.lib.alerts.registry import build_alert_registry
from app.lib.alerts.service import create_alert
from app.models.alert import Alert


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _alert(db, symbol="AAPL", condition_type="price_above", params=None, **kw):
    alert = Alert(
        user_id=1,
        symbol=symbol,
        condition_type=condition_type,
        params=params or {"threshold": 0.5},
        status="armed",
        **kw,
    )
    db.add(alert)
    db.commit()
    return alert


def _env(price):
    return {"data": {"price": price}, "meta": {}}


class TestPrefixedSymbolDispatch:
    def test_pm_symbol_routes_to_prediction_quote_fn(self, db):
        _alert(db, symbol="PM:512329", params={"threshold": 0.5})
        quote_fn = MagicMock()
        prediction_fn = MagicMock(return_value=_env(0.65))
        events = evaluate_alerts(
            db, quote_fn=quote_fn, prediction_quote_fn=prediction_fn
        )
        assert len(events) == 1
        prediction_fn.assert_called_once_with("PM:512329")
        quote_fn.assert_not_called()

    def test_kx_symbol_case_preserved(self, db):
        _alert(db, symbol="KX:KXhighNY-26jul07", params={"threshold": 0.5})
        prediction_fn = MagicMock(return_value=_env(0.65))
        evaluate_alerts(db, quote_fn=MagicMock(), prediction_quote_fn=prediction_fn)
        prediction_fn.assert_called_once_with("KX:KXhighNY-26jul07")

    def test_plain_symbol_still_uses_quote_fn(self, db):
        _alert(db, symbol="AAPL", params={"threshold": 100})
        quote_fn = MagicMock(return_value=_env(150.0))
        prediction_fn = MagicMock()
        events = evaluate_alerts(
            db, quote_fn=quote_fn, prediction_quote_fn=prediction_fn
        )
        assert len(events) == 1
        quote_fn.assert_called_once_with("AAPL")
        prediction_fn.assert_not_called()


class TestArbitrageEvaluator:
    def test_registered(self):
        registry = build_alert_registry()
        assert "arbitrage_opportunity" in registry.condition_types()

    def test_trip_and_no_trip(self):
        registry = build_alert_registry()
        assert registry.evaluate(
            "arbitrage_opportunity", {"min_profit_pct": 2.0}, {"best_profit_pct": 3.5}
        )
        assert not registry.evaluate(
            "arbitrage_opportunity", {"min_profit_pct": 2.0}, {"best_profit_pct": 1.0}
        )
        assert not registry.evaluate(
            "arbitrage_opportunity", {"min_profit_pct": 2.0}, {"best_profit_pct": None}
        )

    def test_validate_requires_min_profit_pct(self):
        registry = build_alert_registry()
        with pytest.raises(ValueError):
            registry.resolve("arbitrage_opportunity").validate({})

    def test_evaluate_alerts_uses_arbitrage_snapshot(self, db):
        _alert(
            db,
            symbol="ARBITRAGE",
            condition_type="arbitrage_opportunity",
            params={"min_profit_pct": 2.0},
        )
        snapshot_fn = MagicMock(return_value={"best_profit_pct": 4.2})
        events = evaluate_alerts(
            db, quote_fn=MagicMock(), arbitrage_snapshot_fn=snapshot_fn
        )
        assert len(events) == 1
        assert events[0]["condition_type"] == "arbitrage_opportunity"

    def test_no_scan_data_no_trip(self, db):
        _alert(
            db,
            symbol="ARBITRAGE",
            condition_type="arbitrage_opportunity",
            params={"min_profit_pct": 2.0},
        )
        snapshot_fn = MagicMock(return_value={"best_profit_pct": None})
        events = evaluate_alerts(
            db, quote_fn=MagicMock(), arbitrage_snapshot_fn=snapshot_fn
        )
        assert events == []


class TestOnlyPredictionFilter:
    def test_skips_plain_symbols_evaluates_prediction_ones(self, db):
        _alert(db, symbol="AAPL", params={"threshold": 100})
        _alert(db, symbol="PM:512329", params={"threshold": 0.5})
        _alert(
            db,
            symbol="ARBITRAGE",
            condition_type="arbitrage_opportunity",
            params={"min_profit_pct": 2.0},
        )
        quote_fn = MagicMock(return_value=_env(150.0))
        prediction_fn = MagicMock(return_value=_env(0.65))
        snapshot_fn = MagicMock(return_value={"best_profit_pct": 4.2})
        events = evaluate_alerts(
            db,
            quote_fn=quote_fn,
            prediction_quote_fn=prediction_fn,
            arbitrage_snapshot_fn=snapshot_fn,
            only_prediction=True,
        )
        assert {e["condition_type"] for e in events} == {
            "price_above",
            "arbitrage_opportunity",
        }
        assert len(events) == 2
        quote_fn.assert_not_called()


class TestSymbolCasePreservation:
    def test_prefixed_symbol_keeps_id_case(self, db):
        alert = create_alert(
            db,
            user_id=1,
            symbol="pm:abcDef123",
            condition_type="price_above",
            params={"threshold": 0.5},
        )
        assert alert.symbol == "PM:abcDef123"

    def test_plain_symbol_uppercased(self, db):
        alert = create_alert(
            db,
            user_id=1,
            symbol="aapl",
            condition_type="price_above",
            params={"threshold": 100},
        )
        assert alert.symbol == "AAPL"


class TestSymbolWidth:
    def test_column_is_80(self):
        assert Alert.symbol.property.columns[0].type.length == 80


class TestSymbolWidthMigration:
    def test_widen_symbol_applies_cleanly_on_sqlite(self, tmp_path, monkeypatch):
        import os

        from alembic import command
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from sqlalchemy import create_engine

        backend_dir = os.path.dirname(os.path.dirname(__file__))
        url = f"sqlite:///{tmp_path / 'migrate.db'}"
        monkeypatch.setenv("DATABASE_URL", url)

        cfg = Config()
        cfg.set_main_option("script_location", os.path.join(backend_dir, "alembic"))
        cfg.set_main_option("sqlalchemy.url", url)

        # Stamp past the pre-existing chain gap (see test_alert_migration).
        command.stamp(cfg, "d5b2c3a4e6f7")
        # Target this migration, not "head", so later migrations don't break it.
        command.upgrade(cfg, "c9e5a3b6d4f0")

        with create_engine(url).connect() as conn:
            rev = MigrationContext.configure(conn).get_current_revision()
        assert rev == "f3b8c4d5e6a7"


class TestSchedulerJob:
    def test_job_registered(self):
        from app.lib.scheduler import scheduler

        assert scheduler.get_job("refresh_prediction_markets") is not None

    def test_job_body_snapshots_and_scans(self):
        from app.lib import prediction_arbitrage

        markets = [
            {
                "platform": "polymarket",
                "market_id": "1",
                "question": "q",
                "yes_bid": 0.5,
                "yes_ask": 0.52,
                "no_bid": 0.48,
                "no_ask": 0.5,
                "last_price": 0.51,
                "volume": 10.0,
                "liquidity": 1000.0,
            }
        ]
        env = {"data": markets, "meta": {}}
        with (
            patch(
                "app.lib.prediction_arbitrage.prediction_markets.get_markets",
                return_value=env,
            ),
            patch(
                "app.lib.prediction_arbitrage.market_cache.append_prediction_snapshot"
            ) as mock_snap,
            patch(
                "app.lib.prediction_arbitrage.run_arbitrage_scan",
                return_value={"opportunities": [], "message": "m"},
            ) as mock_scan,
        ):
            prediction_arbitrage.run_scheduled_refresh()
        assert mock_snap.call_count == len(markets)
        mock_scan.assert_called_once()

    def test_job_evaluates_prediction_alerts_after_scan(self):
        from app.lib import prediction_arbitrage

        with (
            patch(
                "app.lib.prediction_arbitrage.prediction_markets.get_markets",
                return_value={"data": [], "meta": {}},
            ),
            patch(
                "app.lib.prediction_arbitrage.run_arbitrage_scan",
                return_value={"opportunities": [], "message": "m"},
            ),
            patch("app.lib.alerts.evaluation.run_alert_evaluation") as mock_eval,
        ):
            prediction_arbitrage.run_scheduled_refresh()
        mock_eval.assert_called_once_with(only_prediction=True)
