"""Regression tests for issue #47 — non-numeric cost must never crash the log.

A test that drives the harness with a mocked LiteLLM client makes
``hidden.get("response_cost")`` return a ``MagicMock``. Serialized with
``json.dumps(..., default=str)`` it becomes a string that later breaks the
frontend ``cost.toFixed(...)`` call. The logger must coerce cost to ``float |
None`` at write time, and ``read_log`` must coerce on read so existing polluted
files render safely. Tests must also never write to the real ``~/.nirvana/logs``.
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

from app.lib.agent.turn_logger import TurnLogger, read_log


def test_log_dir_is_overridable_and_isolated():
    """TurnLogger writes into the injected dir, not the real ~/.nirvana/logs."""
    with tempfile.TemporaryDirectory() as tmp:
        logger = TurnLogger(conversation_id=1, detailed=True, log_dir=Path(tmp))
        logger.log_turn_end()
        assert (Path(tmp) / "1.jsonl").exists()


def test_env_var_redirects_default_log_dir(monkeypatch):
    """NIRVANA_LOGS_DIR redirects the default dir so tests can't pollute real logs."""
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("NIRVANA_LOGS_DIR", tmp)
        logger = TurnLogger(conversation_id=99, detailed=True)
        logger.log_turn_end()
        assert (Path(tmp) / "99.jsonl").exists()
        assert read_log(99)[0]["event"] == "turn_end"


def test_magicmock_cost_persisted_as_null_not_string():
    """A non-numeric cost (MagicMock) must serialize as null, never a string."""
    with tempfile.TemporaryDirectory() as tmp:
        logger = TurnLogger(conversation_id=2, detailed=True, log_dir=Path(tmp))
        logger.log_llm_call(
            iteration=1,
            input_tokens=10,
            output_tokens=20,
            cost_usd=MagicMock(name="mock._hidden_params.get()"),
            duration_ms=5,
            finish_reason="stop",
        )

        raw = (Path(tmp) / "2.jsonl").read_text().strip()
        entry = json.loads(raw)
        assert entry["event"] == "llm_call"
        # Never a stringified mock; coerced to None (unknown cost).
        assert entry["cost"] is None
        assert "MagicMock" not in raw


def test_numeric_cost_preserved():
    """A real numeric cost is written through unchanged."""
    with tempfile.TemporaryDirectory() as tmp:
        logger = TurnLogger(conversation_id=3, detailed=True, log_dir=Path(tmp))
        logger.log_llm_call(
            iteration=1,
            input_tokens=10,
            output_tokens=20,
            cost_usd=0.0123,
            duration_ms=5,
            finish_reason="stop",
        )
        entry = json.loads((Path(tmp) / "3.jsonl").read_text().strip())
        assert entry["cost"] == 0.0123


def test_read_log_coerces_legacy_polluted_cost():
    """Existing files with a stringified MagicMock cost read back as None."""
    with tempfile.TemporaryDirectory() as tmp:
        polluted = (
            '{"event": "llm_call", "cost": '
            "\"<MagicMock name='mock._hidden_params.get()' id='5214117840'>\"}\n"
            '{"event": "turn_end", "cost": 0.5}\n'
        )
        (Path(tmp) / "4.jsonl").write_text(polluted)

        entries = read_log(4, log_dir=Path(tmp))
        assert entries[0]["cost"] is None
        assert entries[1]["cost"] == 0.5
