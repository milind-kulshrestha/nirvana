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

    from app.lib.files import agents, instructions, mcp_servers, research, skills, views

    for mod in (agents, instructions, mcp_servers, research, skills, views):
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


# ---------------------------------------------------------------------------
# Research kind (artifact substrate)
# ---------------------------------------------------------------------------

RESEARCH_TEXT = (
    "---\n"
    "symbol: AAPL\n"
    "conviction: high\n"
    "tags: [mega-cap]\n"
    "---\n"
    "## Thesis\nCompounding services revenue.\n"
)


def test_research_structured_crud_roundtrip(client):
    resp = client.post(
        "/api/files/research/aapl",
        json={
            "frontmatter": {"symbol": "AAPL", "conviction": "high"},
            "body": "## Thesis\nCompounding.",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["symbol"] == "AAPL"

    listed = client.get("/api/files/research").json()
    assert [r["symbol"] for r in listed] == ["AAPL"]

    one = client.get("/api/files/research/aapl").json()
    assert one["conviction"] == "high"
    assert "Compounding" in one["body"]

    assert client.delete("/api/files/research/aapl").status_code == 204
    assert client.get("/api/files/research/aapl").status_code == 404


def test_research_by_symbol_lookup(client):
    from app.lib.files import research as research_lib

    research_lib.save_research_text("brk-b", "---\nsymbol: BRK.B\n---\nValue.\n")

    resp = client.get("/api/files/research/by-symbol/BRK.B")
    assert resp.status_code == 200
    assert resp.json()["slug"] == "brk-b"

    assert client.get("/api/files/research/by-symbol/ZZZZ").status_code == 404


def test_research_raw_rejects_symbol_slug_mismatch(client):
    resp = client.post(
        "/api/files/research/msft/raw",
        json={"text": RESEARCH_TEXT},  # symbol AAPL under slug msft
    )
    assert resp.status_code == 422


def test_research_raw_roundtrip(client):
    from app.lib.files import research as research_lib

    resp = client.post("/api/files/research/aapl/raw", json={"text": RESEARCH_TEXT})
    assert resp.status_code == 201
    assert research_lib.read_text("aapl") == RESEARCH_TEXT


# ---------------------------------------------------------------------------
# Views kind (artifact substrate)
# ---------------------------------------------------------------------------

VIEW_PAYLOAD = {
    "schema_version": 1,
    "title": "Semiconductor Margins",
    "subjects": ["NVDA"],
    "blocks": [
        {"kind": "markdown", "content": "## Margins"},
        {"kind": "quote_card", "binding": {"source": "quote", "symbol": "NVDA"}},
    ],
}


def test_views_structured_crud_roundtrip(client):
    resp = client.post("/api/files/views/semis", json={"payload": VIEW_PAYLOAD})
    assert resp.status_code == 201
    assert resp.json()["title"] == "Semiconductor Margins"

    listed = client.get("/api/files/views").json()
    # Sidebar file rows render item.name — views mirror title into name.
    assert listed[0]["name"] == "Semiconductor Margins"
    assert "blocks" not in listed[0]

    one = client.get("/api/files/views/semis").json()
    assert len(one["blocks"]) == 2

    assert client.delete("/api/files/views/semis").status_code == 204


def test_views_invalid_block_returns_422(client):
    bad = dict(VIEW_PAYLOAD, blocks=[{"kind": "hologram"}])
    resp = client.post("/api/files/views/bad", json={"payload": bad})
    assert resp.status_code == 422
    assert "hologram" in resp.json()["detail"]


def test_views_raw_invalid_json_returns_422(client):
    resp = client.post("/api/files/views/bad/raw", json={"text": "{nope"})
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# view workflow run endpoints (epic #86, issue #152)
# ---------------------------------------------------------------------------

WORKFLOW_VIEW = dict(
    VIEW_PAYLOAD,
    workflow={"prompt": "Refresh the semis margin view.", "agent_slug": "general"},
)


@pytest.fixture(autouse=True)
def _clear_run_registry():
    import app.lib.views_runner as runner

    runner._runs.clear()
    yield
    runner._runs.clear()


def test_run_missing_workflow_returns_404(client):
    client.post("/api/files/views/plain", json={"payload": VIEW_PAYLOAD})
    resp = client.post("/api/files/views/plain/run")
    assert resp.status_code == 404


def test_run_unknown_view_returns_404(client):
    resp = client.post("/api/files/views/ghost/run")
    assert resp.status_code == 404


def test_run_starts_and_status_reflects(client, monkeypatch):
    import time
    from datetime import datetime

    import app.lib.views_runner as runner

    def fake(slug, *, run_id=None, db=None):
        return runner.RunResult(
            run_id=run_id,
            slug=slug,
            status="completed",
            started_at=datetime.utcnow(),
            completed_at=datetime.utcnow(),
        )

    monkeypatch.setattr(runner, "run_view_workflow", fake)
    client.post("/api/files/views/semis", json={"payload": WORKFLOW_VIEW})

    resp = client.post("/api/files/views/semis/run")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "started"
    run_id = body["run_id"]

    status = None
    for _ in range(100):
        status = client.get(f"/api/files/views/semis/run/{run_id}").json()
        if status["status"] != "started":
            break
        time.sleep(0.02)
    assert status["status"] == "completed"
    assert status["slug"] == "semis"
    assert status["completed_at"] is not None


def test_run_conflict_returns_409(client):
    from datetime import datetime

    import app.lib.views_runner as runner

    client.post("/api/files/views/semis", json={"payload": WORKFLOW_VIEW})
    runner._runs["existing"] = runner.RunResult(
        run_id="existing",
        slug="semis",
        status="started",
        started_at=datetime.utcnow(),
    )

    resp = client.post("/api/files/views/semis/run")
    assert resp.status_code == 409


def test_run_status_unknown_run_id_returns_404(client):
    resp = client.get("/api/files/views/semis/run/nope")
    assert resp.status_code == 404
