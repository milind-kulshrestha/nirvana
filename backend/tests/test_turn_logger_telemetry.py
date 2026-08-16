"""Regression tests for issue #230 — turn correlation + interrupted-call telemetry.

Two guarantees:

* Every event a single turn emits (start, llm, tool, context/wait-resume, end)
  carries the same unique ``turn_id`` so overlapping turns can be untangled.
* An interrupted LLM call is logged with an explicit ``status="interrupted"``
  and unknown usage stays ``null`` — never silently coerced to zero.
"""

import json
import tempfile
from pathlib import Path

from app.lib.agent.turn_logger import TurnLogger, read_log


def _entries(tmp: str, cid: int) -> list[dict]:
    return [
        json.loads(line)
        for line in (Path(tmp) / f"{cid}.jsonl").read_text().splitlines()
    ]


def test_turn_id_stamped_on_every_event():
    """One turn's events all share a single non-empty turn_id."""
    with tempfile.TemporaryDirectory() as tmp:
        log = TurnLogger(conversation_id=1, detailed=True, log_dir=Path(tmp))
        log.log_turn_start(query="q", model="m")
        log.log_llm_call(1, 10, 20, 0.01, 5, "stop")
        log.log_tool_call(1, "save_view", {}, "out", 5, True)
        log.log_context_event("waiting_for_action", iteration=1)
        log.log_turn_end()

        ids = {e.get("turn_id") for e in _entries(tmp, 1)}
        assert len(ids) == 1
        assert next(iter(ids))  # non-empty


def test_turn_ids_are_unique_per_turn():
    """Two loggers (two turns) get distinct ids."""
    with tempfile.TemporaryDirectory() as tmp:
        a = TurnLogger(conversation_id=2, detailed=True, log_dir=Path(tmp))
        b = TurnLogger(conversation_id=2, detailed=True, log_dir=Path(tmp))
        assert a.turn_id != b.turn_id


def test_interrupted_call_logs_unknown_usage_as_null():
    """An interrupted LLM call is flagged and unknown tokens stay null, not 0."""
    with tempfile.TemporaryDirectory() as tmp:
        log = TurnLogger(conversation_id=3, detailed=True, log_dir=Path(tmp))
        log.log_llm_call(
            iteration=1,
            input_tokens=None,
            output_tokens=None,
            cost_usd=None,
            duration_ms=7,
            finish_reason=None,
            status="interrupted",
        )
        entry = read_log(3, log_dir=Path(tmp))[0]
        assert entry["status"] == "interrupted"
        assert entry["in_tok"] is None
        assert entry["out_tok"] is None
