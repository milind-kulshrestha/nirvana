"""Tests for the agent code-execution tool (issue #90).

Slice 1: AST tier classifier — pure compute + data-bridge reads auto-run as
Tier A (READ); risky imports or declared capabilities escalate to Tier B
(WRITE → Ask gate).
"""

import textwrap

from app.lib.agent.code_execution import classify_source, run_python
from app.lib.agent.tool_protocol import ToolClassification


class TestClassifierTierA:
    def test_pure_compute_is_tier_a_read(self):
        c = classify_source("import pandas as pd\nprint(pd.DataFrame({'x': [1, 2]}))")
        assert c.tier == "A"
        assert c.classification == ToolClassification.READ
        assert c.required_capabilities == ()

    def test_data_bridge_import_is_tier_a(self):
        c = classify_source("import nirvana_data\nprint(nirvana_data.history('AAPL'))")
        assert c.tier == "A"
        assert c.classification == ToolClassification.READ

    def test_stdlib_math_is_tier_a(self):
        c = classify_source("import math, json\nprint(math.sqrt(2))")
        assert c.tier == "A"


class TestClassifierTierB:
    def test_requests_import_escalates_to_network(self):
        c = classify_source("import requests\nrequests.get('http://x')")
        assert c.tier == "B"
        assert c.classification == ToolClassification.WRITE
        assert "network" in c.required_capabilities

    def test_from_socket_import_escalates_to_network(self):
        c = classify_source("from socket import socket")
        assert c.tier == "B"
        assert "network" in c.required_capabilities

    def test_subprocess_import_escalates_to_process(self):
        c = classify_source("import subprocess\nsubprocess.run(['ls'])")
        assert c.tier == "B"
        assert "process" in c.required_capabilities

    def test_ctypes_import_escalates_to_native(self):
        c = classify_source("import ctypes")
        assert c.tier == "B"
        assert "native" in c.required_capabilities

    def test_declared_capability_forces_tier_b(self):
        c = classify_source("print('hi')", declared_capabilities=["filesystem"])
        assert c.tier == "B"
        assert "filesystem" in c.required_capabilities

    def test_dotted_import_matches_top_level(self):
        c = classify_source("import urllib.request\nprint('x')")
        assert c.tier == "B"
        assert "network" in c.required_capabilities

    def test_syntax_error_escalates_to_tier_b(self):
        # Cannot prove a script is safe if it will not parse — fail closed.
        c = classify_source("def (: this is not python")
        assert c.tier == "B"
        assert any("parse" in r.lower() or "syntax" in r.lower() for r in c.reasons)


class TestRunner:
    def test_runs_and_captures_stdout(self, tmp_path):
        result = run_python("print('hello world')", workspace=tmp_path)
        assert result.exit_code == 0
        assert result.timed_out is False
        assert "hello world" in result.stdout

    def test_captures_stderr_and_nonzero_exit(self, tmp_path):
        result = run_python(
            "import sys; sys.stderr.write('boom'); sys.exit(3)", workspace=tmp_path
        )
        assert result.exit_code == 3
        assert "boom" in result.stderr
        assert result.timed_out is False

    def test_traceback_on_uncaught_exception(self, tmp_path):
        result = run_python("raise ValueError('nope')", workspace=tmp_path)
        assert result.exit_code != 0
        assert "ValueError" in result.stderr

    def test_timeout_kills_runaway_script(self, tmp_path):
        result = run_python("while True:\n    pass", workspace=tmp_path, timeout=2)
        assert result.timed_out is True
        # A killed process is a structured failure, not a clean exit.
        assert result.exit_code != 0

    def test_stdout_is_truncated(self, tmp_path):
        src = "print('x' * 1000000)"
        result = run_python(src, workspace=tmp_path, max_output_bytes=1000)
        assert result.stdout_truncated is True
        assert len(result.stdout) <= 2000  # bounded near the cap

    def test_cwd_is_the_workspace(self, tmp_path):
        src = "import os; print(os.getcwd())"
        result = run_python(src, workspace=tmp_path)
        assert str(tmp_path) in result.stdout

    def test_artifacts_listed_with_render_hint(self, tmp_path):
        src = textwrap.dedent(
            """
            with open('out.csv', 'w') as f:
                f.write('a,b\\n1,2\\n')
            with open('chart.png', 'wb') as f:
                f.write(b'\\x89PNG fake')
            """
        )
        result = run_python(src, workspace=tmp_path)
        assert result.exit_code == 0
        names = {a["name"]: a for a in result.artifacts}
        assert "out.csv" in names
        assert "chart.png" in names
        assert names["out.csv"]["render_hint"] == "table"
        assert names["chart.png"]["render_hint"] == "image"
        assert names["out.csv"]["size_bytes"] > 0

    def test_entrypoint_not_listed_as_artifact(self, tmp_path):
        result = run_python("print('hi')", workspace=tmp_path)
        names = {a["name"] for a in result.artifacts}
        assert "_main.py" not in names
        assert not any(n.endswith(".py") for n in names)


class TestDataBridge:
    def _seed_db(self, path):
        import duckdb

        con = duckdb.connect(str(path))
        con.execute(
            "CREATE TABLE daily_prices (symbol VARCHAR, date DATE, open DOUBLE, "
            "high DOUBLE, low DOUBLE, close DOUBLE, volume BIGINT)"
        )
        con.execute(
            "INSERT INTO daily_prices VALUES "
            "('AAPL', DATE '2026-01-02', 1, 2, 0.5, 1.5, 100), "
            "('AAPL', DATE '2026-01-03', 1.5, 2.5, 1, 2.0, 200)"
        )
        con.execute(
            "CREATE TABLE quotes_cache (symbol VARCHAR, data JSON, fetched_at TIMESTAMP)"
        )
        con.execute(
            "INSERT INTO quotes_cache VALUES ('AAPL', '{\"price\": 2.0}', now())"
        )
        con.close()

    def test_history_returns_rows_from_cache(self, tmp_path):
        from app.lib.agent.code_execution import inject_data_bridge

        db = tmp_path / "market.duckdb"
        self._seed_db(db)
        inject_data_bridge(tmp_path, db_path=db)
        src = textwrap.dedent(
            """
            import nirvana_data
            df = nirvana_data.history('AAPL')
            print(len(df))
            print(round(float(df['close'].iloc[-1]), 2))
            """
        )
        result = run_python(src, workspace=tmp_path)
        assert result.exit_code == 0, result.stderr
        assert "2" in result.stdout.splitlines()[0]
        assert "2.0" in result.stdout

    def test_quotes_returns_parsed_json(self, tmp_path):
        from app.lib.agent.code_execution import inject_data_bridge

        db = tmp_path / "market.duckdb"
        self._seed_db(db)
        inject_data_bridge(tmp_path, db_path=db)
        src = textwrap.dedent(
            """
            import nirvana_data
            q = nirvana_data.quotes(['AAPL'])
            print(q['AAPL']['price'])
            """
        )
        result = run_python(src, workspace=tmp_path)
        assert result.exit_code == 0, result.stderr
        assert "2.0" in result.stdout

    def test_bridge_connection_is_read_only(self, tmp_path):
        from app.lib.agent.code_execution import inject_data_bridge

        db = tmp_path / "market.duckdb"
        self._seed_db(db)
        inject_data_bridge(tmp_path, db_path=db)
        src = textwrap.dedent(
            """
            import nirvana_data
            con = nirvana_data.connect()
            try:
                con.execute('CREATE TABLE evil (x INTEGER)')
                print('WROTE')
            except Exception:
                print('BLOCKED')
            """
        )
        result = run_python(src, workspace=tmp_path)
        assert result.exit_code == 0, result.stderr
        assert "BLOCKED" in result.stdout
        assert "WROTE" not in result.stdout


class TestBridgeSnapshot:
    """#328: the sandbox reads a snapshot the app exports, never the locked
    cache file; it can also load stored tool results and FRED series."""

    def _seed(self, path):
        import duckdb

        con = duckdb.connect(str(path))
        con.execute(
            "CREATE TABLE daily_prices (symbol VARCHAR, date DATE, open DOUBLE, "
            "high DOUBLE, low DOUBLE, close DOUBLE, volume BIGINT)"
        )
        con.execute(
            "INSERT INTO daily_prices VALUES ('SPY', DATE '2026-01-02', 1, 1, 1, 500, 1)"
        )
        con.execute(
            "CREATE TABLE fred_observations (series_id VARCHAR, date DATE, value DOUBLE)"
        )
        con.execute(
            "INSERT INTO fred_observations VALUES "
            "('BAA', DATE '1990-01-01', 9.5), ('BAA', DATE '1990-02-01', 9.7)"
        )
        return con  # left OPEN read-write, like the running app

    def test_bridge_reads_while_cache_is_locked_read_write(self, tmp_path):
        from app.lib.agent.code_execution import inject_data_bridge

        db = tmp_path / "market.duckdb"
        held = self._seed(db)  # C59/C189: app holds the lock → child was refused
        try:
            ws = tmp_path / "ws"
            inject_data_bridge(ws, db_path=db)
            src = textwrap.dedent(
                """
                import nirvana_data
                print(len(nirvana_data.history('SPY')))
                df = nirvana_data.fred('BAA')
                print(list(df['value']))
                """
            )
            result = run_python(src, workspace=ws)
        finally:
            held.close()
        assert result.exit_code == 0, result.stderr
        assert result.stdout.splitlines()[0] == "1"
        assert "[9.5, 9.7]" in result.stdout

    def test_bridge_loads_stored_tool_result_by_handle(self, tmp_path):
        import json

        from app.lib.agent import result_store
        from app.lib.agent.code_execution import inject_data_bridge

        rows = [{"date": f"2000-01-{d:02d}", "value": d} for d in range(1, 21)]
        result_store.for_model(
            7, "macro", {}, json.dumps({"data": {"observations": rows}, "meta": {}})
        )
        db = tmp_path / "market.duckdb"
        self._seed(db).close()
        ws = tmp_path / "ws"
        inject_data_bridge(ws, db_path=db, conversation_id=7)
        src = textwrap.dedent(
            """
            import nirvana_data
            df = nirvana_data.result('r1')
            print(len(df), int(df['value'].sum()))
            """
        )
        result = run_python(src, workspace=ws)
        assert result.exit_code == 0, result.stderr
        assert result.stdout.strip() == "20 210"


class TestDynamicPermission:
    """resolve() must consult a per-invocation classification hook so a single
    execute_python tool can auto-run (Tier A) or Ask (Tier B) by script content."""

    def _tool(self):
        from app.lib.agent.tool_protocol import Tool

        return Tool(
            name="execute_python",
            description="run python",
            input_schema={},
            classification=ToolClassification.WRITE,
            handler=lambda i, c: None,
            dynamic_classification=lambda inp: classify_source(
                inp.get("code", ""), inp.get("capabilities", [])
            ).classification,
        )

    def test_tier_a_script_resolves_to_allow(self):
        from app.lib.agent.permissions import resolve, Allow

        assert isinstance(resolve(self._tool(), {"code": "print(1)"}), Allow)

    def test_tier_b_import_resolves_to_ask(self):
        from app.lib.agent.permissions import resolve, Ask

        assert isinstance(resolve(self._tool(), {"code": "import requests"}), Ask)

    def test_declared_capability_resolves_to_ask(self):
        from app.lib.agent.permissions import resolve, Ask

        assert isinstance(
            resolve(self._tool(), {"code": "print(1)", "capabilities": ["network"]}),
            Ask,
        )

    def test_config_deny_still_wins_over_dynamic(self):
        from app.lib.agent.permissions import resolve, Deny

        decision = resolve(
            self._tool(),
            {"code": "print(1)"},
            config={"permissions": {"deny": ["execute_python"]}},
        )
        assert isinstance(decision, Deny)


class TestExecutePythonHandler:
    def _ctx(self):
        from app.lib.agent.tool_protocol import ToolContext

        return ToolContext(db=None, user_id=1, conversation_id=42)

    def test_tier_a_returns_structured_output(self, tmp_path, monkeypatch):
        import app.lib.agent.code_execution as ce

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        import asyncio

        result = asyncio.run(
            ce.handle_execute_python({"code": "print('hi from agent')"}, self._ctx())
        )
        assert result.is_error is False
        assert "hi from agent" in result.output["stdout"]
        assert result.output["tier"] == "A"
        assert result.output["exit_code"] == 0

    def test_artifacts_surface_in_output(self, tmp_path, monkeypatch):
        import app.lib.agent.code_execution as ce

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        import asyncio

        code = "open('report.md', 'w').write('# hi')"
        result = asyncio.run(ce.handle_execute_python({"code": code}, self._ctx()))
        names = {a["name"] for a in result.output["artifacts"]}
        assert "report.md" in names

    def test_timeout_is_structured_failure_not_error(self, tmp_path, monkeypatch):
        import app.lib.agent.code_execution as ce

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        import asyncio

        result = asyncio.run(
            ce.handle_execute_python(
                {"code": "while True:\n    pass", "_timeout": 2}, self._ctx()
            )
        )
        # Structured failure — is_error stays False so the circuit breaker (which
        # keys on ToolResult.error) is not tripped by a single runaway script.
        assert result.is_error is False
        assert result.output["timed_out"] is True

    def test_workspace_is_per_conversation(self, tmp_path, monkeypatch):
        import app.lib.agent.code_execution as ce

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        import asyncio

        asyncio.run(ce.handle_execute_python({"code": "print(1)"}, self._ctx()))
        assert (tmp_path / "conv_42").is_dir()


class TestEnrichArtifacts:
    """Artifact manifest gets a fetch URL + inline text content (issue #92)."""

    def test_adds_url_keyed_on_conversation(self, tmp_path):
        from app.lib.agent.code_execution import enrich_artifacts

        p = tmp_path / "chart.png"
        p.write_bytes(b"\x89PNG")
        art = {
            "name": "chart.png",
            "path": str(p),
            "size_bytes": 4,
            "render_hint": "image",
        }
        [out] = enrich_artifacts([art], conv="42")
        assert out["url"] == "/api/artifacts/exec/42/chart.png"

    def test_image_has_no_inline_content(self, tmp_path):
        from app.lib.agent.code_execution import enrich_artifacts

        p = tmp_path / "chart.png"
        p.write_bytes(b"\x89PNG\x00binary")
        art = {
            "name": "chart.png",
            "path": str(p),
            "size_bytes": 10,
            "render_hint": "image",
        }
        [out] = enrich_artifacts([art], conv="42")
        assert "content" not in out

    def test_inlines_text_content_for_csv_table(self, tmp_path):
        from app.lib.agent.code_execution import enrich_artifacts

        p = tmp_path / "out.csv"
        p.write_text("a,b\n1,2\n")
        art = {
            "name": "out.csv",
            "path": str(p),
            "size_bytes": p.stat().st_size,
            "render_hint": "table",
        }
        [out] = enrich_artifacts([art], conv="42")
        assert out["content"] == "a,b\n1,2\n"
        assert out["content_truncated"] is False

    def test_inlines_markdown_json_text(self, tmp_path):
        from app.lib.agent.code_execution import enrich_artifacts

        for name, hint, body in [
            ("note.md", "markdown", "# Title\n"),
            ("data.json", "json", '{"x": 1}'),
            ("log.txt", "text", "hello\n"),
        ]:
            p = tmp_path / name
            p.write_text(body)
            art = {
                "name": name,
                "path": str(p),
                "size_bytes": p.stat().st_size,
                "render_hint": hint,
            }
            [out] = enrich_artifacts([art], conv="7")
            assert out["content"] == body

    def test_large_text_is_truncated(self, tmp_path):
        from app.lib.agent.code_execution import enrich_artifacts, _ARTIFACT_CONTENT_CAP

        p = tmp_path / "big.txt"
        p.write_text("x" * (_ARTIFACT_CONTENT_CAP + 5000))
        art = {
            "name": "big.txt",
            "path": str(p),
            "size_bytes": p.stat().st_size,
            "render_hint": "text",
        }
        [out] = enrich_artifacts([art], conv="7")
        assert out["content_truncated"] is True
        assert len(out["content"]) <= _ARTIFACT_CONTENT_CAP

    def test_binary_table_parquet_has_no_content(self, tmp_path):
        from app.lib.agent.code_execution import enrich_artifacts

        p = tmp_path / "data.parquet"
        p.write_bytes(b"PAR1\x00\xff\xfe binary")
        art = {
            "name": "data.parquet",
            "path": str(p),
            "size_bytes": 12,
            "render_hint": "table",
        }
        [out] = enrich_artifacts([art], conv="7")
        assert "content" not in out
        assert out["url"] == "/api/artifacts/exec/7/data.parquet"


class TestHandlerSurfacesEnrichedArtifacts:
    def _ctx(self):
        from app.lib.agent.tool_protocol import ToolContext

        return ToolContext(db=None, user_id=1, conversation_id=7)

    def test_handle_execute_python_enriches_artifacts(self, tmp_path, monkeypatch):
        import app.lib.agent.code_execution as ce
        import asyncio

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        code = "open('out.csv', 'w').write('sym,px\\nAAPL,191\\n')"
        result = asyncio.run(ce.handle_execute_python({"code": code}, self._ctx()))
        [art] = result.output["artifacts"]
        assert art["url"] == "/api/artifacts/exec/7/out.csv"
        assert art["content"].startswith("sym,px")

    def test_adhoc_conversation_uses_adhoc_segment(self, tmp_path, monkeypatch):
        import app.lib.agent.code_execution as ce
        from app.lib.agent.tool_protocol import ToolContext
        import asyncio

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        ctx = ToolContext(db=None, user_id=1, conversation_id=None)
        code = "open('out.txt', 'w').write('hi')"
        result = asyncio.run(ce.handle_execute_python({"code": code}, ctx))
        [art] = result.output["artifacts"]
        assert art["url"] == "/api/artifacts/exec/adhoc/out.txt"


def test_execute_python_registered_in_builtin_registry():
    from app.lib.agent.builtin_tools import build_builtin_registry

    registry = build_builtin_registry()
    tool = registry.get("execute_python")
    assert tool is not None
    assert tool.dynamic_classification is not None
