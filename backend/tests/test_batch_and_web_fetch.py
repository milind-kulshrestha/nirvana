"""Tests for batch `stocks` / `macro` pulls and `web_fetch` full-source reader."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.lib.agent.builtin_tools import build_builtin_registry
from app.lib.agent.delegate_task import read_only_registry
from app.lib.agent.prompts import TOOL_PROSE
from app.lib.agent.tool_executor import execute_tool
from app.lib.agent.tool_protocol import ToolClassification, ToolContext


class TestBatchStocksAndMacro:
    @pytest.mark.asyncio
    async def test_stocks_quote_batch_returns_combined_rows_and_errors(self):
        reg = build_builtin_registry()
        tool = reg.get("stocks")
        ctx = ToolContext(db=None, user_id=1, conversation_id=501)

        def fake_quote(sym):
            if sym == "BAD":
                return {"data": None, "meta": {"symbol": sym, "error": "Not found"}}
            return {
                "data": {"price": 100.0 if sym == "SPY" else 200.0, "change_pct": 1.2},
                "meta": {"symbol": sym, "source": "yfinance", "as_of": "2026-12-18T00:00:00+00:00", "ttl_seconds": 900, "is_stale": False},
            }

        with (
            patch("app.lib.market_data.get_quote", side_effect=fake_quote),
            patch("app.lib.market_data.get_ma_200", return_value={"data": 95.0, "meta": {}}),
        ):
            res = await execute_tool(
                tool, {"operation": "quote", "symbols": ["spy", "qqq", "bad"]}, ctx
            )

        assert not res.is_error, res.error
        data = res.output["data"]
        assert data["symbols"] == ["SPY", "QQQ", "BAD"]
        assert len(data["rows"]) == 2
        assert {r["symbol"] for r in data["rows"]} == {"SPY", "QQQ"}
        assert "BAD" in data["errors"]

    @pytest.mark.asyncio
    async def test_stocks_history_batch_returns_long_format_rows(self):
        reg = build_builtin_registry()
        tool = reg.get("stocks")
        ctx = ToolContext(db=None, user_id=1, conversation_id=502)

        def fake_history(sym, months=6, interval="1d", adjusted=False):
            return {
                "data": [
                    {"date": "2025-01-01", "close": 100.0 if sym == "LQD" else 90.0},
                    {"date": "2025-02-01", "close": 102.0 if sym == "LQD" else 92.0},
                ],
                "meta": {"symbol": sym, "source": "yfinance", "as_of": "2026-12-18T00:00:00+00:00", "ttl_seconds": 3600, "is_stale": False},
            }

        with patch("app.lib.market_data.get_history", side_effect=fake_history):
            res = await execute_tool(
                tool,
                {
                    "operation": "history",
                    "symbols": ["LQD", "TLT"],
                    "months": 120,
                    "interval": "1mo",
                    "adjusted": True,
                },
                ctx,
            )

        assert not res.is_error, res.error
        data = res.output["data"]
        assert data["adjusted"] is True
        assert data["interval"] == "1mo"
        assert len(data["rows"]) == 4
        assert {r["symbol"] for r in data["rows"]} == {"LQD", "TLT"}

    @pytest.mark.asyncio
    async def test_macro_series_batch_returns_combined_observations(self):
        reg = build_builtin_registry()
        tool = reg.get("macro")
        ctx = ToolContext(db=None, user_id=1, conversation_id=503)

        def fake_fred(sid, start=None, end=None, frequency=None):
            return {
                "data": {
                    "series_id": sid.upper(),
                    "observations": [
                        {"date": "2025-01-01", "value": 4.5 if sid == "DGS10" else 4.2},
                    ],
                },
                "meta": {"symbol": sid.upper(), "source": "fred", "as_of": "2026-12-18T00:00:00+00:00", "ttl_seconds": 86400, "is_stale": False},
            }

        with patch("app.lib.market_data.get_fred_series", side_effect=fake_fred):
            res = await execute_tool(
                tool,
                {"operation": "series", "series_ids": ["DGS2", "DGS10"], "start": "2020-01-01"},
                ctx,
            )

        assert not res.is_error, res.error
        data = res.output["data"]
        assert data["series_ids"] == ["DGS2", "DGS10"]
        assert len(data["rows"]) == 2
        assert {r["series_id"] for r in data["rows"]} == {"DGS2", "DGS10"}


class TestWebFetchTool:
    def test_web_fetch_registered_as_read_and_in_prose(self):
        reg = build_builtin_registry()
        tool = reg.get("web_fetch")
        assert tool is not None
        assert tool.classification == ToolClassification.READ
        assert "web_fetch" in read_only_registry().names
        assert "web_fetch" in TOOL_PROSE

    @pytest.mark.asyncio
    async def test_web_fetch_rejects_non_http_or_localhost_urls(self):
        reg = build_builtin_registry()
        tool = reg.get("web_fetch")
        ctx = ToolContext(db=None, user_id=1, conversation_id=504)

        for bad_url in ("file:///etc/passwd", "http://127.0.0.1:6900/api", "http://localhost/secret"):
            res = await execute_tool(tool, {"url": bad_url}, ctx)
            assert res.is_error

    @pytest.mark.asyncio
    async def test_web_fetch_http_fallback_extracts_clean_text(self):
        reg = build_builtin_registry()
        tool = reg.get("web_fetch")
        ctx = ToolContext(db=None, user_id=1, conversation_id=505)

        fake_resp = MagicMock()
        fake_resp.raise_for_status = MagicMock()
        fake_resp.text = "<html><head><title>FOMC Statement</title><style>body{}</style></head><body><h1>Policy Decision</h1><p>The Committee decided to maintain the target range.</p></body></html>"

        from unittest.mock import PropertyMock
        from app.config import settings

        with (
            patch.object(type(settings), "EXA_API_KEY", new_callable=PropertyMock, return_value=""),
            patch("httpx.get", return_value=fake_resp),
        ):
            res = await execute_tool(
                tool, {"url": "https://www.federalreserve.gov/newsevents/pressreleases/monetary2026.htm"}, ctx
            )

        assert not res.is_error, res.error
        assert res.output["source"] == "http"
        assert "maintain the target range" in res.output["text"]
        assert "body{}" not in res.output["text"]


class TestPythonSandboxAnalyticsStack:
    def test_sandbox_runs_matplotlib_chart_and_statsmodels_hac_ols(self, tmp_path):
        from app.lib.agent.code_execution import run_python

        code = (
            "import numpy as np\n"
            "import statsmodels.api as sm\n"
            "import matplotlib.pyplot as plt\n"
            "x = np.arange(1, 37, dtype=float)\n"
            "y = 0.5 + 0.2 * x + np.sin(x) * 0.1\n"
            "model = sm.OLS(y, sm.add_constant(x)).fit(cov_type='HAC', cov_kwds={'maxlags': 3})\n"
            "print(f'slope={model.params[1]:.4f} t={model.tvalues[1]:.2f}')\n"
            "fig, ax = plt.subplots(figsize=(4, 2))\n"
            "ax.plot(x, y)\n"
            "fig.savefig('fit.png', dpi=72)\n"
        )
        res = run_python(code, workspace=tmp_path)
        assert res.exit_code == 0, res.stderr
        slope = float(res.stdout.split("slope=")[1].split()[0])
        assert abs(slope - 0.2) < 0.01
        assert any(a["name"] == "fit.png" and a["render_hint"] == "image" for a in res.artifacts)

