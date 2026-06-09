"""Tests for portfolio API routes: import derivation, override, re-import preserve."""

import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.routes.auth import get_current_user
from app.routes import portfolio as portfolio_routes


# Minimal Fidelity-style CSV with one Roth IRA account holding AAPL.
_CSV = (
    "Account Number,Account Name,Symbol,Description,Quantity,Last Price,"
    "Last Price Change,Current Value,Today's Gain/Loss Dollar,"
    "Today's Gain/Loss Percent,Total Gain/Loss Dollar,Total Gain/Loss Percent,"
    "Percent Of Account,Cost Basis Total,Average Cost Basis,Type\n"
    "X12345,Jane Roth IRA,AAPL,APPLE INC,10,$150.00,$1.00,$1500.00,$10.00,"
    "0.5%,$100.00,7.1%,100%,$1400.00,$140.00,Cash\n"
)


def _make_app(session_factory):
    app = FastAPI()

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    from app.models.user import User

    fake_user = User(id=1, email="test@test.com", password_hash="x")

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: fake_user
    app.include_router(portfolio_routes.router, prefix="/api/portfolio")
    return app


@pytest.fixture
def client():
    import app.models  # noqa: F401 — registers ORM models on Base.metadata

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    return TestClient(_make_app(Session))


def _import(client, csv=_CSV):
    return client.post(
        "/api/portfolio/import",
        files={"file": ("positions.csv", io.BytesIO(csv.encode()), "text/csv")},
    )


def test_import_derives_account_type(client):
    resp = _import(client)
    assert resp.status_code == 200

    positions = client.get("/api/portfolio/positions").json()
    assert positions["accounts"][0]["type"] == "Roth IRA"
    assert positions["positions"][0]["account_type"] == "Roth IRA"


def test_patch_override_account_type(client):
    _import(client)
    resp = client.patch(
        "/api/portfolio/accounts/X12345", json={"account_type": "Rollover IRA"}
    )
    assert resp.status_code == 200
    assert resp.json()["account_type"] == "Rollover IRA"

    positions = client.get("/api/portfolio/positions").json()
    assert positions["accounts"][0]["type"] == "Rollover IRA"


def test_patch_unknown_account_404(client):
    resp = client.patch("/api/portfolio/accounts/NOPE", json={"account_type": "HSA"})
    assert resp.status_code == 404


def test_reimport_preserves_override(client):
    _import(client)
    client.patch(
        "/api/portfolio/accounts/X12345", json={"account_type": "Rollover IRA"}
    )

    # Re-import the same CSV (delete-then-reinsert) — override must survive.
    _import(client)
    positions = client.get("/api/portfolio/positions").json()
    assert positions["accounts"][0]["type"] == "Rollover IRA"
