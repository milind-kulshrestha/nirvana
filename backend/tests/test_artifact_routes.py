"""Tests for the read-only artifact-serving routes (issue #92).

Serves execute_python manifest artifacts (files under the per-conversation exec
workspace) and research-doc assets to the frontend, with path-traversal guards.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.lib.agent.code_execution as ce
from app.routes import artifacts as artifact_routes
from app.routes.auth import get_current_user


def _make_client():
    from app.models.user import User

    test_app = FastAPI()
    fake_user = User(id=1, email="test@test.com", password_hash="x")
    test_app.dependency_overrides[get_current_user] = lambda: fake_user
    test_app.include_router(artifact_routes.router, prefix="/api/artifacts")
    return TestClient(test_app)


@pytest.fixture
def exec_root(tmp_path, monkeypatch):
    monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
    ws = tmp_path / "conv_7"
    ws.mkdir()
    return ws


def test_serves_exec_artifact_bytes(exec_root):
    (exec_root / "chart.png").write_bytes(b"\x89PNGdata")
    client = _make_client()
    resp = client.get("/api/artifacts/exec/7/chart.png")
    assert resp.status_code == 200
    assert resp.content == b"\x89PNGdata"
    assert resp.headers["content-type"].startswith("image/png")


def test_serves_csv_artifact(exec_root):
    (exec_root / "out.csv").write_text("a,b\n1,2\n")
    client = _make_client()
    resp = client.get("/api/artifacts/exec/7/out.csv")
    assert resp.status_code == 200
    assert resp.text == "a,b\n1,2\n"


def test_missing_artifact_is_404(exec_root):
    client = _make_client()
    resp = client.get("/api/artifacts/exec/7/nope.png")
    assert resp.status_code == 404


def test_traversal_is_rejected(exec_root):
    # A parent-escaping single segment resolves outside the workspace.
    client = _make_client()
    resp = client.get("/api/artifacts/exec/7/..")
    assert resp.status_code in (400, 404)
    # The exec root itself must never be served as a file.
    assert not resp.content.startswith(b"\x89PNG")


@pytest.fixture
def research_home(tmp_path, monkeypatch):
    from app.lib.files import base, research

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()
    research._cache.clear()
    research._cache_loaded = False
    research._cache_fingerprint = (0.0, 0)
    return tmp_path


def test_serves_research_asset(research_home, tmp_path):
    from app.lib.files import research

    src = tmp_path / "chart.png"
    src.write_bytes(b"\x89PNGresearch")
    research.attach_assets("aapl", [("chart.png", src, "image")])

    client = _make_client()
    resp = client.get("/api/artifacts/research/aapl/chart.png")
    assert resp.status_code == 200
    assert resp.content == b"\x89PNGresearch"


def test_missing_research_asset_is_404(research_home):
    client = _make_client()
    resp = client.get("/api/artifacts/research/aapl/nope.png")
    assert resp.status_code == 404
