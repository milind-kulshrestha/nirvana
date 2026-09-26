"""Tests for the Phase 7 Settings sub-endpoints.

Covers:
  - Permissions GET/PUT round-trip through config.json.
  - Reset-to-starters re-seeds missing files without overwriting existing.
  - Updated user prefs (ai_memory_enabled) via PUT /api/auth/me.
  - Memory: DELETE /api/memory/facts clears the whole user's facts.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp dir and reset config singleton."""
    monkeypatch.setenv("HOME", str(tmp_path))

    # Point the config + file roots at the temp dir.
    from app.lib import config_manager as cm
    from app.lib.files import base as files_base

    monkeypatch.setattr(cm, "CONFIG_DIR", tmp_path / ".nirvana")
    monkeypatch.setattr(cm, "CONFIG_PATH", tmp_path / ".nirvana" / "config.json")
    monkeypatch.setattr(files_base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    # Force the singleton to re-load against the new path.
    cm.config_manager._loaded = False
    cm.config_manager._cache = {}

    yield tmp_path


@pytest.fixture
def db_session():
    """In-memory SQLite session for tests that touch the User / MemoryFact tables."""
    from app.database import Base
    from app import models  # noqa: F401 — register models

    # StaticPool + check_same_thread=False so the TestClient request thread
    # can share the in-memory DB created on the test thread.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine)
    session = TestingSession()
    yield session
    session.close()


@pytest.fixture
def test_user(db_session):
    from app.models.user import User

    user = User(email="t@t.com", password_hash="x", ai_memory_enabled=True)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def client(db_session, test_user):
    from app.database import get_db
    from app.routes import settings as settings_routes
    from app.routes import memory as memory_routes
    from app.routes import auth as auth_routes
    from app.routes.auth import get_current_user

    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: test_user
    app.include_router(settings_routes.router, prefix="/api/settings")
    app.include_router(memory_routes.router, prefix="/api/memory")
    app.include_router(auth_routes.router, prefix="/api/auth")
    return TestClient(app)


# ---------------------------------------------------------------------------
# Permissions
# ---------------------------------------------------------------------------


def test_permissions_default_is_empty(tmp_home, client):
    resp = client.get("/api/settings/permissions")
    assert resp.status_code == 200
    assert resp.json() == {"allow": [], "deny": []}


def test_permissions_round_trip(tmp_home, client):
    resp = client.put(
        "/api/settings/permissions",
        json={"allow": ["get_*"], "deny": ["delete_*"]},
    )
    assert resp.status_code == 200
    assert resp.json() == {"allow": ["get_*"], "deny": ["delete_*"]}

    resp2 = client.get("/api/settings/permissions")
    assert resp2.json() == {"allow": ["get_*"], "deny": ["delete_*"]}


# ---------------------------------------------------------------------------
# Reset-to-starters
# ---------------------------------------------------------------------------


def test_reset_starters_seeds_missing_files(tmp_home, client):
    resp = client.post("/api/settings/reset-starters")
    assert resp.status_code == 200
    summary = resp.json()["restored"]
    # At minimum the four kinds should be keyed in the summary.
    assert "agents" in summary
    assert "skills" in summary
    assert "custom-instructions" in summary
    assert "mcp-servers" in summary
    # Starter content actually exists, so some slugs should be reported.
    assert summary["agents"], "starter agents should have been seeded"


def test_reset_starters_preserves_existing(tmp_home, client):
    # Run once to seed.
    client.post("/api/settings/reset-starters")
    agents_dir = tmp_home / ".nirvana" / "agents"
    sample = next(agents_dir.glob("*.md"))
    sample.write_text("---\nname: Edited\ndescription: by user\n---\nmine.\n")

    # Run again — must not overwrite user edits.
    resp = client.post("/api/settings/reset-starters")
    assert resp.status_code == 200
    assert "Edited" in sample.read_text()


# ---------------------------------------------------------------------------
# User prefs (ai_memory_enabled)
# ---------------------------------------------------------------------------


def test_get_me_reports_memory_flag(client, test_user):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ai_memory_enabled"] is True
    assert body["email"] == "t@t.com"


def test_put_me_toggles_memory_flag(client, db_session, test_user):
    resp = client.put("/api/auth/me", json={"ai_memory_enabled": False})
    assert resp.status_code == 200
    assert resp.json()["ai_memory_enabled"] is False

    db_session.refresh(test_user)
    assert test_user.ai_memory_enabled is False


# ---------------------------------------------------------------------------
# Memory: clear-all facts
# ---------------------------------------------------------------------------


def test_delete_all_facts_clears_user_scope(client, db_session, test_user):
    from app.models.memory_fact import MemoryFact

    db_session.add_all(
        [
            MemoryFact(
                user_id=test_user.id,
                fact_type="pref",
                content="dark mode",
                confidence=0.9,
            ),
            MemoryFact(
                user_id=test_user.id, fact_type="pref", content="terse", confidence=0.8
            ),
        ]
    )
    db_session.commit()

    resp = client.delete("/api/memory/facts")
    assert resp.status_code == 200
    assert resp.json() == {"deleted": 2}

    remaining = db_session.query(MemoryFact).filter_by(user_id=test_user.id).count()
    assert remaining == 0


# ---------------------------------------------------------------------------
# Status: OpenRouter is the required key, but an existing Anthropic key
# satisfies it (#304) so current users are not re-onboarded.
# ---------------------------------------------------------------------------


def test_status_reports_only_openrouter_as_required(tmp_home, client):
    resp = client.get("/api/settings/status")
    assert resp.status_code == 200
    # With a brand-new config, only openrouter should be flagged missing.
    assert resp.json()["missing_keys"] == ["openrouter_api_key"]


@pytest.mark.parametrize("key", ["openrouter_api_key", "anthropic_api_key"])
def test_status_no_missing_keys_when_either_llm_key_set(tmp_home, client, key):
    assert client.put("/api/settings", json={key: "sk-test-123456"}).status_code == 200
    assert client.get("/api/settings/status").json()["missing_keys"] == []


def test_openrouter_key_persists_masked(tmp_home, client):
    from app.lib.config_manager import config_manager

    body = client.put(
        "/api/settings", json={"openrouter_api_key": "sk-or-v1-abcdef"}
    ).json()
    assert body["openrouter_api_key"] != "sk-or-v1-abcdef"
    assert config_manager.get("openrouter_api_key") == "sk-or-v1-abcdef"


# ---------------------------------------------------------------------------
# Kalshi credentials (#143) — key-ID + PEM persist and come back masked
# ---------------------------------------------------------------------------


def test_kalshi_credentials_persist_masked(tmp_home, client):
    from app.lib.config_manager import config_manager

    # Build a PEM-shaped multiline string at runtime (no key-block literal in source).
    marker = "-" * 5
    body_line = "MHcCAQEEfake"
    pem = f"{marker}BEGIN EC PRIVATE KEY{marker}\n{body_line}\n{marker}END EC PRIVATE KEY{marker}"
    resp = client.put(
        "/api/settings",
        json={"kalshi_api_key_id": "abcd-1234", "kalshi_private_key_pem": pem},
    )
    assert resp.status_code == 200
    body = resp.json()
    # Both are secret keys → returned masked, never echoed in the clear.
    assert body["kalshi_api_key_id"] != "abcd-1234"
    assert body_line not in body["kalshi_private_key_pem"]
    # ...but the real values are what got persisted.
    assert config_manager.get("kalshi_api_key_id") == "abcd-1234"
    assert config_manager.get("kalshi_private_key_pem") == pem
