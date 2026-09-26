"""Tests for the alerts REST API (issue #81).

Thin HTTP layer over ``app.lib.alerts.service`` + the evaluator registry. Covers
list/create/edit/delete/re-arm scoped to the current user, plus the
registry-driven ``/conditions`` endpoint that feeds the create dropdown.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.alert import Alert
from app.models.user import User
from app.routes import alerts as alert_routes
from app.routes.auth import get_current_user


def _make_client(current_user_id=1):
    """Build a TestClient over the alerts router on a fresh in-memory DB."""
    import app.models  # noqa: F401 — register all ORM models on Base.metadata

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    seed = Session()
    seed.add(User(id=1, email="a@nirvana.app", password_hash="x"))
    seed.add(User(id=2, email="b@nirvana.app", password_hash="x"))
    seed.commit()
    seed.close()

    test_app = FastAPI()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    user = User(id=current_user_id, email="x@nirvana.app", password_hash="x")
    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.include_router(alert_routes.router, prefix="/api/alerts")

    client = TestClient(test_app)
    client._Session = Session
    return client


def _create(client, **overrides):
    payload = {
        "symbol": "AAPL",
        "condition_type": "price_above",
        "params": {"threshold": 200.0},
        "repeat": False,
    }
    payload.update(overrides)
    return client.post("/api/alerts", json=payload)


# --- GET /api/alerts/conditions ------------------------------------------------


def test_conditions_lists_registry_with_param_schemas():
    client = _make_client()
    resp = client.get("/api/alerts/conditions")
    assert resp.status_code == 200
    conditions = resp.json()["conditions"]
    by_type = {c["condition_type"]: c for c in conditions}
    assert set(by_type) == {
        "price_above",
        "price_below",
        "arbitrage_opportunity",
        "news_breaking",
    }
    assert by_type["price_above"]["param_schema"]["threshold"]["type"] == "number"


# --- POST /api/alerts ----------------------------------------------------------


def test_create_persists_alert_for_current_user():
    client = _make_client(current_user_id=1)
    resp = _create(client, symbol="msft")
    assert resp.status_code == 201
    body = resp.json()
    assert body["symbol"] == "MSFT"  # normalized upper
    assert body["status"] == "armed"

    db = client._Session()
    row = db.query(Alert).one()
    assert row.user_id == 1
    db.close()


def test_create_rejects_unknown_condition():
    client = _make_client()
    resp = _create(client, condition_type="phase_of_moon")
    assert resp.status_code == 422


def test_create_rejects_malformed_params():
    client = _make_client()
    resp = _create(client, params={"threshold": "abc"})
    assert resp.status_code == 422


# --- GET /api/alerts -----------------------------------------------------------


def test_list_returns_only_current_users_alerts():
    client = _make_client(current_user_id=1)
    _create(client, symbol="AAPL")
    # seed an alert owned by user 2 directly
    db = client._Session()
    db.add(
        Alert(
            user_id=2,
            symbol="TSLA",
            condition_type="price_above",
            params={"threshold": 1.0},
            status="armed",
        )
    )
    db.commit()
    db.close()

    resp = client.get("/api/alerts")
    assert resp.status_code == 200
    alerts = resp.json()["alerts"]
    assert [a["symbol"] for a in alerts] == ["AAPL"]
    row = alerts[0]
    assert set(row) >= {
        "id",
        "symbol",
        "condition_type",
        "params",
        "repeat",
        "status",
        "message",
        "last_triggered_at",
        "created_at",
    }


# --- PATCH /api/alerts/{id} -----------------------------------------------------


def test_patch_edits_params_message_repeat():
    client = _make_client()
    created = _create(client).json()
    resp = client.patch(
        f"/api/alerts/{created['id']}",
        json={"params": {"threshold": 250.0}, "message": "hi", "repeat": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["params"] == {"threshold": 250.0}
    assert body["message"] == "hi"
    assert body["repeat"] is True


def test_patch_rearm_moves_triggered_to_armed():
    client = _make_client()
    created = _create(client).json()
    db = client._Session()
    db.query(Alert).filter_by(id=created["id"]).update({"status": "triggered"})
    db.commit()
    db.close()

    resp = client.patch(f"/api/alerts/{created['id']}", json={"rearm": True})
    assert resp.status_code == 200
    assert resp.json()["status"] == "armed"


def test_patch_other_users_alert_is_404():
    client = _make_client(current_user_id=1)
    db = client._Session()
    other = Alert(
        user_id=2,
        symbol="TSLA",
        condition_type="price_above",
        params={"threshold": 1.0},
        status="armed",
    )
    db.add(other)
    db.commit()
    other_id = other.id
    db.close()

    resp = client.patch(f"/api/alerts/{other_id}", json={"message": "x"})
    assert resp.status_code == 404


def test_patch_invalid_params_is_422():
    client = _make_client()
    created = _create(client).json()
    resp = client.patch(
        f"/api/alerts/{created['id']}", json={"params": {"threshold": "abc"}}
    )
    assert resp.status_code == 422


# --- DELETE /api/alerts/{id} ----------------------------------------------------


def test_delete_removes_alert():
    client = _make_client()
    created = _create(client).json()
    resp = client.delete(f"/api/alerts/{created['id']}")
    assert resp.status_code == 204

    db = client._Session()
    assert db.query(Alert).filter_by(id=created["id"]).first() is None
    db.close()


def test_delete_other_users_alert_is_404():
    client = _make_client(current_user_id=1)
    db = client._Session()
    other = Alert(
        user_id=2,
        symbol="TSLA",
        condition_type="price_above",
        params={"threshold": 1.0},
        status="armed",
    )
    db.add(other)
    db.commit()
    other_id = other.id
    db.close()

    resp = client.delete(f"/api/alerts/{other_id}")
    assert resp.status_code == 404
