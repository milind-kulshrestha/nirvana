"""Tests for the persistent per-conversation Python kernel (Epic H4 / #204)."""

import textwrap

import pytest

from app.lib.agent.kernel_session import KernelManager


@pytest.fixture
def manager():
    mgr = KernelManager(max_sessions=3, idle_ttl_seconds=60.0)
    yield mgr
    mgr.shutdown_all()


class TestKernelPersistence:
    def test_variables_persist_across_calls(self, manager, tmp_path):
        r1 = manager.execute("conv-1", "x = 21\ny = [1, 2, 3]", workspace=tmp_path)
        assert r1.exit_code == 0
        assert r1.timed_out is False
        assert any(v.startswith("x") for v in r1.variables)

        r2 = manager.execute("conv-1", "print(x * 2, sum(y))", workspace=tmp_path)
        assert r2.exit_code == 0
        assert "42 6" in r2.stdout

    def test_conversations_have_isolated_namespaces(self, manager, tmp_path):
        w1 = tmp_path / "c1"
        w2 = tmp_path / "c2"
        manager.execute("conv-a", "secret_val = 999", workspace=w1)
        r = manager.execute("conv-b", "print(secret_val)", workspace=w2)
        assert r.exit_code != 0
        assert "NameError" in r.stderr

    def test_reset_clears_namespace(self, manager, tmp_path):
        manager.execute("conv-1", "alpha = 123", workspace=tmp_path)
        r = manager.execute("conv-1", "print(alpha)", workspace=tmp_path, reset=True)
        assert r.exit_code != 0
        assert "NameError" in r.stderr

    def test_exception_preserves_prior_variables(self, manager, tmp_path):
        manager.execute("conv-1", "keep_me = 'alive'", workspace=tmp_path)
        r_err = manager.execute("conv-1", "raise RuntimeError('boom')", workspace=tmp_path)
        assert r_err.exit_code != 0
        assert "RuntimeError: boom" in r_err.stderr

        r_ok = manager.execute("conv-1", "print(keep_me)", workspace=tmp_path)
        assert r_ok.exit_code == 0
        assert "alive" in r_ok.stdout

    def test_sys_exit_returns_code_without_killing_kernel(self, manager, tmp_path):
        manager.execute("conv-1", "v = 7", workspace=tmp_path)
        r_exit = manager.execute("conv-1", "import sys; sys.exit(3)", workspace=tmp_path)
        assert r_exit.exit_code == 3
        r_after = manager.execute("conv-1", "print(v)", workspace=tmp_path)
        assert r_after.exit_code == 0
        assert "7" in r_after.stdout


class TestKernelSafetyAndLifecycle:
    def test_timeout_kills_and_recovers_on_next_call(self, manager, tmp_path):
        manager.execute("conv-t", "before = 1", workspace=tmp_path)
        r_to = manager.execute(
            "conv-t", "while True:\n    pass", workspace=tmp_path, timeout=2
        )
        assert r_to.timed_out is True
        assert r_to.exit_code is None
        assert r_to.kernel_restarted is True

        # Next call must succeed on a fresh kernel (old variable gone).
        r_next = manager.execute("conv-t", "print('recovered')", workspace=tmp_path)
        assert r_next.exit_code == 0
        assert "recovered" in r_next.stdout

        r_old = manager.execute("conv-t", "print(before)", workspace=tmp_path)
        assert r_old.exit_code != 0
        assert "NameError" in r_old.stderr

    def test_artifacts_detected_on_create_and_overwrite(self, manager, tmp_path):
        r1 = manager.execute(
            "conv-art",
            textwrap.dedent(
                """
                with open('table.csv', 'w') as f:
                    f.write('a,b\\n1,2\\n')
                """
            ),
            workspace=tmp_path,
        )
        assert r1.exit_code == 0
        assert [a["name"] for a in r1.artifacts] == ["table.csv"]

        # Overwriting the same file in a later cell should re-surface it as an artifact.
        r2 = manager.execute(
            "conv-art",
            textwrap.dedent(
                """
                import time
                time.sleep(0.02)
                with open('table.csv', 'w') as f:
                    f.write('a,b\\n3,4\\n5,6\\n')
                """
            ),
            workspace=tmp_path,
        )
        assert r2.exit_code == 0
        assert [a["name"] for a in r2.artifacts] == ["table.csv"]

    def test_lru_eviction_caps_live_sessions(self, manager, tmp_path):
        for i in range(4):
            r = manager.execute(f"c-{i}", f"val = {i}", workspace=tmp_path / f"w{i}")
            assert r.exit_code == 0
        assert manager.active_count() <= 3

    def test_stripped_env_hides_parent_secrets(self, manager, tmp_path, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-secret-test")
        r = manager.execute(
            "conv-env",
            "import os; print(os.environ.get('OPENROUTER_API_KEY', 'MISSING'))",
            workspace=tmp_path,
        )
        assert r.exit_code == 0
        assert "MISSING" in r.stdout
        assert "sk-secret-test" not in r.stdout


class TestExecutePythonPersistentWiring:
    def test_handle_execute_python_persists_vars_and_validates_result_model(
        self, tmp_path, monkeypatch
    ):
        import asyncio
        import app.lib.agent.code_execution as ce
        from app.lib.agent.kernel_session import default_kernel_manager
        from app.lib.agent.result_models import PythonExecutionResult
        from app.lib.agent.tool_protocol import ToolContext

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        ctx = ToolContext(db=None, user_id=1, conversation_id=404)
        try:
            r1 = asyncio.run(
                ce.handle_execute_python({"code": "portfolio_beta = 1.25"}, ctx)
            )
            assert r1.error is None
            parsed1 = PythonExecutionResult.model_validate(r1.output)
            assert parsed1.persistent is True
            assert any("portfolio_beta" in v for v in parsed1.variables)

            r2 = asyncio.run(
                ce.handle_execute_python({"code": "print(portfolio_beta * 2)"}, ctx)
            )
            assert r2.error is None
            parsed2 = PythonExecutionResult.model_validate(r2.output)
            assert "2.5" in parsed2.stdout

            r3 = asyncio.run(
                ce.handle_execute_python(
                    {"code": "print(portfolio_beta)", "reset": True}, ctx
                )
            )
            assert r3.output["exit_code"] != 0
            assert "NameError" in r3.output["stderr"]
        finally:
            default_kernel_manager.shutdown("404")

    def test_handle_execute_python_non_persistent_flag_is_stateless(
        self, tmp_path, monkeypatch
    ):
        import asyncio
        import app.lib.agent.code_execution as ce
        from app.lib.agent.tool_protocol import ToolContext

        monkeypatch.setattr(ce, "_EXEC_ROOT", tmp_path)
        ctx = ToolContext(db=None, user_id=1, conversation_id=405)
        r1 = asyncio.run(
            ce.handle_execute_python(
                {"code": "ephemeral = 1", "persistent": False}, ctx
            )
        )
        assert r1.output["persistent"] is False
        r2 = asyncio.run(
            ce.handle_execute_python(
                {"code": "print(ephemeral)", "persistent": False}, ctx
            )
        )
        assert r2.output["exit_code"] != 0
        assert "NameError" in r2.output["stderr"]

