"""Intraday breaking-news alerts (issue #185).

Covers the ``news_breaking`` evaluator, the server-side gating in
``app.lib.alerts.news_gating`` (recency, tier, undated, dedupe, global cooldown,
best-of-batch), the Jev importance scorer + deterministic fallback, and the
wiring through ``evaluate_alerts``. Jev is stubbed; nothing hits the network.
"""

import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.lib.alerts import news_gating
from app.lib.alerts.evaluation import evaluate_alerts
from app.lib.alerts.news_gating import (
    breaking_snapshot,
    fallback_score,
    jev_score,
)
from app.lib.alerts.registry import build_alert_registry
from app.models.alert import Alert
from app.models.briefing import NewsItem, NewsSymbolLink
from app.models.user import User

NOW = datetime.datetime(2026, 9, 26, 15, 0, 0)


@pytest.fixture
def db():
    import app.models  # noqa: F401

    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    session.add(User(id=1, email="local@nirvana.app", password_hash="x"))
    session.commit()
    yield session
    session.close()


def _arm(db, **kwargs):
    defaults = dict(
        user_id=1,
        symbol="AAPL",
        condition_type="news_breaking",
        params={},
        status="armed",
    )
    defaults.update(kwargs)
    alert = Alert(**defaults)
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


_n = 0


def _news(db, symbol="AAPL", *, minutes_ago=5, tier=1, title=None, undated=False):
    global _n
    _n += 1
    item = NewsItem(
        guid_hash=f"h{_n}",
        feed_name="Reuters Business",
        feed_url="https://example.com/rss",
        title=title or f"Apple headline {_n}",
        link=f"https://example.com/{_n}",
        source_tier=tier,
        published_missing=undated,
        published_at=None if undated else NOW - datetime.timedelta(minutes=minutes_ago),
    )
    db.add(item)
    db.commit()
    db.add(NewsSymbolLink(news_item_id=item.id, symbol=symbol, match_kind="ticker", matched_text=symbol))
    db.commit()
    return item


def _const(score):
    return lambda item, symbol: score


# --- evaluator -----------------------------------------------------------------


def test_registry_describes_news_breaking_with_param_schema():
    by_type = {c["condition_type"]: c for c in build_alert_registry().describe()}
    schema = by_type["news_breaking"]["param_schema"]
    assert schema["min_importance"]["type"] == "number"
    assert "sensitivity" in schema


@pytest.mark.parametrize(
    "params",
    [
        {"min_importance": "high"},
        {"min_importance": -1},
        {"min_importance": 101},
        {"sensitivity": "everything"},
    ],
)
def test_validate_rejects_malformed_params(params):
    ev = build_alert_registry().resolve("news_breaking")
    with pytest.raises(ValueError):
        ev.validate(params)


def test_validate_accepts_defaults_and_full_params():
    ev = build_alert_registry().resolve("news_breaking")
    ev.validate({})
    ev.validate({"min_importance": 40, "sensitivity": "critical"})


def _cand(importance):
    return {"headline": "x", "importance": importance}


def test_evaluate_thresholds():
    ev = build_alert_registry().resolve("news_breaking")
    assert ev.evaluate({}, {"breaking": None}) is False
    assert ev.evaluate({}, {}) is False
    # default: max(min_importance 40, critical-and-high floor 50)
    assert ev.evaluate({}, {"breaking": _cand(49)}) is False
    assert ev.evaluate({}, {"breaking": _cand(50)}) is True
    assert ev.evaluate({"sensitivity": "critical"}, {"breaking": _cand(69)}) is False
    assert ev.evaluate({"sensitivity": "critical"}, {"breaking": _cand(70)}) is True
    assert ev.evaluate({"min_importance": 80}, {"breaking": _cand(75)}) is False


# --- gating --------------------------------------------------------------------


def test_candidate_matches_schema_e(db):
    alert = _arm(db)
    item = _news(db, title="Apple halts production")
    snap = breaking_snapshot(db, alert, NOW, importance_fn=_const(62))
    assert snap["guid_hash"] == item.guid_hash
    assert snap["breaking"] == {
        "headline": "Apple halts production",
        "source": "Reuters Business",
        "tier": 1,
        "importance": 62,
        "link": item.link,
        "published_at": item.published_at.isoformat(),
    }


def test_stale_undated_tier3_and_unlinked_are_not_breaking(db):
    alert = _arm(db)
    _news(db, minutes_ago=61)
    _news(db, undated=True)
    _news(db, tier=3)
    _news(db, symbol="MSFT")
    snap = breaking_snapshot(db, alert, NOW, importance_fn=_const(99))
    assert snap["breaking"] is None


def test_already_fired_headline_is_deduped(db):
    item = _news(db)
    alert = _arm(db, params={"_fired": [item.guid_hash]})
    assert (
        breaking_snapshot(db, alert, NOW, importance_fn=_const(99))["breaking"] is None
    )


def test_best_of_batch_picks_max_importance_then_newest(db):
    alert = _arm(db)
    low = _news(db, minutes_ago=1, title="low")
    high_old = _news(db, minutes_ago=30, title="high old")
    high_new = _news(db, minutes_ago=10, title="high new")
    scores = {low.guid_hash: 50, high_old.guid_hash: 80, high_new.guid_hash: 80}
    snap = breaking_snapshot(
        db, alert, NOW, importance_fn=lambda item, sym: scores[item.guid_hash]
    )
    assert snap["breaking"]["headline"] == "high new"


def test_global_cooldown_per_user(db):
    _arm(
        db,
        symbol="MSFT",
        last_triggered_at=NOW - datetime.timedelta(minutes=10),
    )
    alert = _arm(db)
    _news(db)
    assert (
        breaking_snapshot(db, alert, NOW, importance_fn=_const(99))["breaking"] is None
    )
    later = NOW + datetime.timedelta(minutes=6)
    assert breaking_snapshot(db, alert, later, importance_fn=_const(99))["breaking"]


def test_aware_now_is_compared_as_utc(db):
    alert = _arm(db)
    _news(db, minutes_ago=5)
    aware = NOW.replace(tzinfo=datetime.timezone.utc)
    assert breaking_snapshot(db, alert, aware, importance_fn=_const(99))["breaking"]


# --- importance scoring --------------------------------------------------------


class _Resp:
    def __init__(self, body, status=200):
        self._body, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http error")

    def json(self):
        return self._body


def _jev_body(probabilities, confidence=0.9):
    return {
        "answers": {
            "importance": {
                "type": "score",
                "score": 0.0,
                "confidence": confidence,
                "probabilities": probabilities,
            }
        }
    }


def test_jev_score_maps_probabilities_to_0_100():
    calls = []

    def post(url, **kw):
        calls.append((url, kw))
        return _Resp(_jev_body({"0": 0, "1": 0, "2": 0.5, "3": 0.5}))

    assert jev_score("Apple halts", "AAPL", api_key="k", post=post) == 84
    url, kw = calls[0]
    assert url == "https://openrouter.ai/api/alpha/decisions"
    assert kw["headers"]["Authorization"] == "Bearer k"
    assert kw["timeout"] == 5
    q = kw["json"]["questions"]["importance"]
    assert kw["json"]["model"] == "typesafe/jev-1.13"
    assert q["type"] == "score" and len(q["criteria"]) == 4


def test_jev_score_none_on_low_confidence_error_or_no_key():
    low = lambda url, **kw: _Resp(_jev_body({"3": 1}, confidence=0.4))  # noqa: E731
    assert jev_score("t", "AAPL", api_key="k", post=low) is None

    def boom(url, **kw):
        raise TimeoutError

    assert jev_score("t", "AAPL", api_key="k", post=boom) is None
    assert (
        jev_score("t", "AAPL", api_key="k", post=lambda u, **k: _Resp({}, 500)) is None
    )

    def never(url, **kw):
        raise AssertionError("must not call without a key")

    assert jev_score("t", "AAPL", api_key="", post=never) is None


def test_fallback_score_tier_base_plus_keywords_capped():
    assert fallback_score("Apple opens a store", 1) == 40
    assert fallback_score("Apple opens a store", 2) == 25
    assert fallback_score("Apple CEO resigns amid SEC investigation", 2) == 25 + 3 * 15
    assert (
        fallback_score(
            "Breaking: bankruptcy lawsuit fraud investigation halt recall", 1
        )
        == 100
    )


def test_default_importance_falls_back_without_key(db, monkeypatch):
    monkeypatch.setattr(news_gating, "_api_key", lambda: "")
    news_gating._cached_importance.cache_clear()
    item = _news(db, tier=1, title="Apple faces SEC investigation")
    assert news_gating.default_importance(item, "AAPL") == 40 + 2 * 15


# --- evaluate_alerts wiring ----------------------------------------------------


def _no_quotes(symbol):
    raise AssertionError("news alerts must not fetch quotes")


def test_trip_records_dedupe_and_event_carries_headline(db, monkeypatch):
    alert = _arm(db, repeat=True, message="AAPL news")
    item = _news(db, title="Apple recalls iPhone")
    snap_fn = lambda a: breaking_snapshot(db, a, NOW, importance_fn=_const(75))  # noqa: E731

    events = evaluate_alerts(
        db, quote_fn=_no_quotes, now=NOW, breaking_snapshot_fn=snap_fn
    )

    assert len(events) == 1
    assert events[0]["breaking"]["headline"] == "Apple recalls iPhone"
    assert events[0]["breaking"]["link"] == item.link
    db.refresh(alert)
    assert alert.status == "armed"  # repeat re-arms
    assert alert.params["_fired"] == [item.guid_hash]

    # Past both cooldowns and still recent, the same headline never re-fires.
    monkeypatch.setitem(news_gating.DEFAULTS, "recency_minutes", 120)
    later = NOW + datetime.timedelta(minutes=61)
    snap_later = lambda a: breaking_snapshot(db, a, later, importance_fn=_const(75))  # noqa: E731
    assert (
        evaluate_alerts(
            db, quote_fn=_no_quotes, now=later, breaking_snapshot_fn=snap_later
        )
        == []
    )


def test_below_threshold_does_not_trip(db):
    alert = _arm(db)
    _news(db)
    snap_fn = lambda a: breaking_snapshot(db, a, NOW, importance_fn=_const(45))  # noqa: E731
    assert (
        evaluate_alerts(db, quote_fn=_no_quotes, now=NOW, breaking_snapshot_fn=snap_fn)
        == []
    )
    db.refresh(alert)
    assert alert.status == "armed" and alert.params.get("_fired") is None


def test_one_alert_per_user_per_batch(db):
    _arm(db, symbol="AAPL")
    _arm(db, symbol="MSFT")
    _news(db, symbol="AAPL")
    _news(db, symbol="MSFT")
    snap_fn = lambda a: breaking_snapshot(db, a, NOW, importance_fn=_const(90))  # noqa: E731
    events = evaluate_alerts(
        db, quote_fn=_no_quotes, now=NOW, breaking_snapshot_fn=snap_fn
    )
    assert len(events) == 1


def test_feeds_refreshed_only_when_news_alert_armed(db, monkeypatch):
    calls = []
    monkeypatch.setattr(
        news_gating,
        "refresh_breaking_news",
        lambda db, user_ids: calls.append(user_ids),
    )
    _arm(db, condition_type="price_above", params={"threshold": 1.0})
    quote = lambda s: {"data": {"price": 0.5}, "meta": {}}  # noqa: E731
    evaluate_alerts(db, quote_fn=quote, now=NOW)
    assert calls == []

    _arm(db, symbol="AAPL")
    _arm(db, symbol="MSFT")
    evaluate_alerts(db, quote_fn=quote, now=NOW)
    assert calls == [{1}]


def test_feed_failure_is_logged_skip_not_trip(db, monkeypatch):
    def boom(config, **kw):
        raise RuntimeError("feeds down")

    monkeypatch.setattr(news_gating, "fetch_all_feeds", boom)
    news_gating.refresh_breaking_news(db, {1})  # must not raise
    _arm(db)
    quote = lambda s: {"data": {"price": 0.5}, "meta": {}}  # noqa: E731
    assert evaluate_alerts(db, quote_fn=quote, now=NOW) == []


def test_staged_published_at_is_normalized_to_utc(db):
    from app.lib.briefing.feeds import FeedItem, stage_news_items

    edt = datetime.timezone(datetime.timedelta(hours=-4))
    stage_news_items(
        db,
        [
            FeedItem(
                guid_hash="tz1",
                feed_name="MarketWatch",
                feed_url="u",
                title="t",
                link="l",
                summary=None,
                published_at=datetime.datetime(2026, 9, 26, 10, 0, tzinfo=edt),
            )
        ],
    )
    row = db.query(NewsItem).filter_by(guid_hash="tz1").one()
    assert row.published_at == datetime.datetime(2026, 9, 26, 14, 0)
