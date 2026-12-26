"""Tests for script-backed compute blocks (Epic H4 / #204).

Covers view schema validation for `compute` blocks and the Tier-A-gated
`POST /api/bindings/compute` execution + TTL cache endpoint.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.lib.agent import scripts as scripts_mod
from app.lib.files import base as files_base
from app.lib.files import views as views_mod
from app.lib.files.base import FrontmatterError
from app.models.user import User
from app.routes import bindings as bindings_routes
from app.routes.auth import get_current_user
from app.routes.bindings import clear_compute_cache


@pytest.fixture
def isolated_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(files_base, "NIRVANA_ROOT", tmp_path)
    files_base.invalidate_caches("views")
    clear_compute_cache()
    yield tmp_path
    clear_compute_cache()
    files_base.invalidate_caches("views")


@pytest.fixture
def client(isolated_workspace):
    test_app = FastAPI()
    test_app.include_router(bindings_routes.router, prefix="/api/bindings")
    dummy = User(id=1, email="local@nirvana.app", password_hash="x")
    test_app.dependency_overrides[get_current_user] = lambda: dummy
    return TestClient(test_app)


class TestComputeBlockValidation:
    def test_placeholder_compute_block_without_script_still_valid(self, isolated_workspace):
        doc = views_mod.save_view(
            "legacy-compute",
            {
                "title": "Legacy",
                "blocks": [{"kind": "compute", "label": "RRS spread"}],
            },
        )
        assert doc.blocks[0]["kind"] == "compute"

    def test_script_backed_compute_block_validates(self, isolated_workspace):
        doc = views_mod.save_view(
            "live-compute",
            {
                "title": "Live Compute",
                "blocks": [
                    {
                        "kind": "compute",
                        "script": "intl-rs",
                        "label": "International ETF RS",
                        "params": {"benchmark": "SPY"},
                    }
                ],
            },
        )
        assert doc.blocks[0]["script"] == "intl-rs"
        assert doc.blocks[0]["params"] == {"benchmark": "SPY"}

    def test_invalid_script_slug_rejected(self, isolated_workspace):
        with pytest.raises(FrontmatterError):
            views_mod.save_view(
                "bad-compute",
                {
                    "title": "Bad",
                    "blocks": [{"kind": "compute", "script": "../escape"}],
                },
            )

    def test_non_dict_params_rejected(self, isolated_workspace):
        with pytest.raises(FrontmatterError):
            views_mod.save_view(
                "bad-params",
                {
                    "title": "Bad",
                    "blocks": [
                        {"kind": "compute", "script": "good-slug", "params": ["nope"]}
                    ],
                },
            )


class TestComputeEndpoint:
    def test_runs_tier_a_script_returning_structured_table_block_with_cache(
        self, client, isolated_workspace
    ):
        scripts_mod.save_script(
            "intl-table",
            (
                "import json\n"
                "bench = params.get('benchmark', 'SPY')\n"
                "block = {\n"
                "    'kind': 'table',\n"
                "    'columns': ['ETF', 'vs ' + bench],\n"
                "    'rows': [{'ETF': 'EFA', 'vs ' + bench: '+2.4%'}],\n"
                "}\n"
                "print(json.dumps(block))\n"
            ),
            description="Sample table block",
        )

        r1 = client.post(
            "/api/bindings/compute",
            json={"script": "intl-table", "params": {"benchmark": "QQQ"}},
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["status"] == "ok"
        assert body1["tier"] == "A"
        assert body1["cached"] is False
        assert body1["block"]["kind"] == "table"
        assert body1["block"]["columns"] == ["ETF", "vs QQQ"]

        # Second call hits TTL cache
        r2 = client.post(
            "/api/bindings/compute",
            json={"script": "intl-table", "params": {"benchmark": "QQQ"}},
        )
        assert r2.status_code == 200
        assert r2.json()["cached"] is True

        # refresh=True bypasses cache
        r3 = client.post(
            "/api/bindings/compute",
            json={"script": "intl-table", "params": {"benchmark": "QQQ"}, "refresh": True},
        )
        assert r3.status_code == 200
        assert r3.json()["cached"] is False

    def test_plain_stdout_script_returns_stdout_and_null_block(
        self, client, isolated_workspace
    ):
        scripts_mod.save_script("hello-out", "print('spread = +42bp')\n")
        r = client.post("/api/bindings/compute", json={"script": "hello-out"})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["block"] is None
        assert "spread = +42bp" in body["stdout"]

    def test_tier_b_script_is_blocked_without_executing(
        self, client, isolated_workspace
    ):
        scripts_mod.save_script(
            "net-script",
            "import requests\nopen('should_not_exist.txt', 'w').write('x')\n",
        )
        r = client.post("/api/bindings/compute", json={"script": "net-script"})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "blocked"
        assert body["tier"] == "B"
        assert "network" in body["capabilities"]
        assert not (isolated_workspace / "scripts" / "net-script" / "run" / "should_not_exist.txt").exists()

    def test_missing_script_returns_404(self, client, isolated_workspace):
        r = client.post("/api/bindings/compute", json={"script": "does-not-exist"})
        assert r.status_code == 404

    def test_runtime_error_degrades_to_error_status(self, client, isolated_workspace):
        scripts_mod.save_script("boom-script", "raise ValueError('bad math')\n")
        r = client.post("/api/bindings/compute", json={"script": "boom-script"})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "error"
        assert body["exit_code"] != 0
        assert "ValueError: bad math" in body["stderr"]
