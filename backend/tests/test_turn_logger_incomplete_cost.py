"""Regression tests for issue #233 — incomplete turns must count toward cost.

``list_logged_conversations().total_cost`` historically summed ``turn_end.cost``
only, so LLM calls in interrupted/cancelled turns that never reached
``turn_end`` were dropped from the user-visible total (C117: $1.635 shown vs
$6.097 actually recorded). The ground-truth per-call record is ``llm_call.cost``;
the total must aggregate from those, regardless of whether every turn ended, and
without double-counting a completed turn's calls against its own ``turn_end``.
"""

import tempfile
from pathlib import Path

from app.lib.agent.turn_logger import TurnLogger, list_logged_conversations


def _cost_for(cid: int) -> float | None:
    for row in list_logged_conversations():
        if row["conversation_id"] == cid:
            return row["total_cost"]
    raise AssertionError(f"conversation {cid} not listed")


def test_incomplete_turn_llm_calls_count_toward_total(monkeypatch):
    """Calls in a turn that never reached turn_end still contribute to the total."""
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("NIRVANA_LOGS_DIR", tmp)
        log = TurnLogger(conversation_id=117, detailed=True, log_dir=Path(tmp))
        # Completed turn: two calls + a turn_end summary.
        log.log_turn_start(query="q", model="m")
        log.log_llm_call(1, 10, 20, 1.0, 5, "stop")
        log.log_llm_call(2, 10, 20, 0.5, 5, "stop")
        log.log_turn_end()
        # Incomplete turn: a call but NO turn_end (interrupted).
        log2 = TurnLogger(conversation_id=117, detailed=True, log_dir=Path(tmp))
        log2.log_turn_start(query="q2", model="m")
        log2.log_llm_call(1, 10, 20, 2.0, 5, "stop")

        # 1.0 + 0.5 + 2.0 = 3.5 — the incomplete turn's 2.0 must not be dropped,
        # and the completed turn's calls must not be double-counted (turn_end
        # also carries 1.5, which must be ignored).
        assert _cost_for(117) == 3.5


def test_completed_turn_only_log_unchanged(monkeypatch):
    """A log where every turn ended reports the same total as before."""
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("NIRVANA_LOGS_DIR", tmp)
        log = TurnLogger(conversation_id=200, detailed=True, log_dir=Path(tmp))
        log.log_turn_start(query="q", model="m")
        log.log_llm_call(1, 10, 20, 0.25, 5, "stop")
        log.log_llm_call(2, 10, 20, 0.75, 5, "stop")
        log.log_turn_end()

        assert _cost_for(200) == 1.0


def test_non_numeric_llm_cost_degrades_safely(monkeypatch):
    """A polluted / null llm_call cost contributes 0, never corrupts the total."""
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("NIRVANA_LOGS_DIR", tmp)
        polluted = (
            '{"event": "llm_call", "cost": "<MagicMock>"}\n'
            '{"event": "llm_call", "cost": null}\n'
            '{"event": "llm_call", "cost": 0.4}\n'
        )
        (Path(tmp) / "300.jsonl").write_text(polluted)

        assert _cost_for(300) == 0.4
