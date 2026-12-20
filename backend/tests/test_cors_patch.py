"""Regression tests for CORS preflight support including PATCH."""

from fastapi.testclient import TestClient

from app.main import app


def test_cors_preflight_allows_patch():
    client = TestClient(app)
    res = client.options(
        "/api/inbox/1",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
        },
    )
    assert res.status_code == 200
    allow_methods = res.headers.get("access-control-allow-methods", "")
    assert "PATCH" in allow_methods
