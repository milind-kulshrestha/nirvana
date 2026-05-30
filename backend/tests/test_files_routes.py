"""Tests for the raw-text file routes backing the Monaco editor (Phase 6).

The structured CRUD routes (frontmatter + body) already exist; these cover the
``/raw`` sub-routes that read and write the on-disk file text verbatim so the
editor can show and save exactly what's on disk.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp dir and reset per-kind caches."""
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import agents, instructions, mcp_servers, skills

    for mod in (agents, instructions, mcp_servers, skills):
        mod._cache.clear()
        mod._cache_loaded = False
        mod._cache_fingerprint = (0.0, 0)

    yield tmp_path


@pytest.fixture
def client():
    from app.database import get_db
    from app.models.user import User
    from app.routes import files as files_routes
    from app.routes.auth import get_current_user

    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user] = lambda: User(
        id=1, email="test@test.com", password_hash="x"
    )
    app.include_router(files_routes.router, prefix="/api/files")
    return TestClient(app)


AGENT_TEXT = (
    "---\n"
    "name: Macro Strategist\n"
    "description: Top-down macro analysis\n"
    "---\n"
    "You are a macro strategist. Reason top-down.\n"
)


def test_read_raw_returns_file_text(client):
    from app.lib.files import agents as agents_lib

    agents_lib.save_agent_text("macro-strategist", AGENT_TEXT)

    resp = client.get("/api/files/agents/macro-strategist/raw")

    assert resp.status_code == 200
    body = resp.json()
    assert body["slug"] == "macro-strategist"
    assert body["kind"] == "agents"
    assert body["text"] == AGENT_TEXT


def test_read_raw_missing_returns_404(client):
    resp = client.get("/api/files/agents/does-not-exist/raw")
    assert resp.status_code == 404


def test_save_raw_writes_verbatim(client):
    from app.lib.files import agents as agents_lib

    new_text = AGENT_TEXT.replace("top-down", "bottom-up")
    resp = client.put(
        "/api/files/agents/macro-strategist/raw",
        json={"text": new_text},
    )

    assert resp.status_code == 200
    assert resp.json()["text"] == new_text
    # The bytes on disk match exactly what we sent.
    assert agents_lib.read_text("macro-strategist") == new_text


def test_save_raw_invalid_frontmatter_returns_422(client):
    bad = "---\nname: [unclosed\n---\nbody"
    resp = client.put(
        "/api/files/agents/macro-strategist/raw",
        json={"text": bad},
    )
    assert resp.status_code == 422


def test_save_raw_invalid_mcp_json_returns_422(client):
    resp = client.put(
        "/api/files/mcp-servers/broken/raw",
        json={"text": "{not valid json"},
    )
    assert resp.status_code == 422


def test_raw_unknown_kind_returns_404(client):
    resp = client.get("/api/files/widgets/foo/raw")
    assert resp.status_code == 404


def test_create_raw_writes_new_file(client):
    from app.lib.files import agents as agents_lib

    resp = client.post(
        "/api/files/agents/fresh/raw",
        json={"text": AGENT_TEXT},
    )

    assert resp.status_code == 201
    assert resp.json()["text"] == AGENT_TEXT
    assert agents_lib.read_text("fresh") == AGENT_TEXT


def test_create_raw_conflict_when_slug_exists(client):
    from app.lib.files import agents as agents_lib

    agents_lib.save_agent_text("dup", AGENT_TEXT)

    resp = client.post(
        "/api/files/agents/dup/raw",
        json={"text": AGENT_TEXT},
    )

    assert resp.status_code == 409


def test_create_raw_rejects_bad_frontmatter(client):
    resp = client.post(
        "/api/files/agents/bad/raw",
        json={"text": "no frontmatter here"},
    )
    assert resp.status_code == 422
