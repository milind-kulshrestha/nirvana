"""Tests for issue #133 — usage insights aggregation from turn logs.

Locked acceptance conditions (RED-first):

1. Cost is SUMMED from the JSONL ``cost`` field, never re-derived from token
   counts.
2. Null-cost entries surface as "cost unknown" (a count), never counted as zero.
3. Pricing / unknown-model flagging uses ``litellm.get_model_info`` (the loaded
   cost map), not a hardcoded dict — unknown models are flagged, not guessed.
4. Aggregation respects the lookback window using each entry's ``ts``.

The report is a SECTION inside the existing Log Inspector — that surface is
covered by the frontend tests.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.lib.agent.usage_insights import compute_usage_insights


def _write(dir_: Path, cid: int, lines: list[dict]) -> None:
    (dir_ / f"{cid}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


def _iso(days_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def test_cost_is_summed_from_cost_field_not_derived(tmp_path):
    """Total cost is the sum of the logged ``cost`` field, not token math."""
    _write(
        tmp_path,
        1,
        [
            {
                "event": "turn_start",
                "ts": _iso(1),
                "model": "anthropic/claude-sonnet-4-6",
            },
            # Big token counts, tiny logged cost: proves we sum the field, not
            # re-derive from tokens (which would be far larger).
            {
                "event": "llm_call",
                "ts": _iso(1),
                "in_tok": 1_000_000,
                "out_tok": 500_000,
                "cost": 0.01,
            },
            {
                "event": "llm_call",
                "ts": _iso(1),
                "in_tok": 1_000_000,
                "out_tok": 500_000,
                "cost": 0.02,
            },
        ],
    )
    report = compute_usage_insights(days=30, log_dir=tmp_path)
    assert report["total_cost"] == 0.03
    assert report["total_input_tokens"] == 2_000_000
    assert report["total_output_tokens"] == 1_000_000


def test_null_cost_surfaces_as_unknown_not_zero(tmp_path):
    """A null cost is counted as unknown, never summed as 0.0."""
    _write(
        tmp_path,
        2,
        [
            {
                "event": "turn_start",
                "ts": _iso(1),
                "model": "anthropic/claude-sonnet-4-6",
            },
            {
                "event": "llm_call",
                "ts": _iso(1),
                "in_tok": 10,
                "out_tok": 5,
                "cost": 0.5,
            },
            {
                "event": "llm_call",
                "ts": _iso(1),
                "in_tok": 10,
                "out_tok": 5,
                "cost": None,
            },
        ],
    )
    report = compute_usage_insights(days=30, log_dir=tmp_path)
    assert report["total_cost"] == 0.5
    # The null-cost call is surfaced explicitly, not silently zero.
    assert report["unknown_cost_calls"] == 1
    # Per-model breakdown carries the same signal.
    model = report["by_model"]["anthropic/claude-sonnet-4-6"]
    assert model["cost"] == 0.5
    assert model["unknown_cost_calls"] == 1


def test_pricing_uses_litellm_not_hardcoded_and_flags_unknown(tmp_path):
    """Known models get pricing from litellm; unknown models are flagged."""
    _write(
        tmp_path,
        3,
        [
            {
                "event": "turn_start",
                "ts": _iso(1),
                "model": "anthropic/claude-sonnet-4-6",
            },
            {
                "event": "llm_call",
                "ts": _iso(1),
                "in_tok": 100,
                "out_tok": 50,
                "cost": 0.001,
            },
            {
                "event": "turn_start",
                "ts": _iso(1),
                "model": "fictional/not-a-real-model-xyz",
            },
            {
                "event": "llm_call",
                "ts": _iso(1),
                "in_tok": 100,
                "out_tok": 50,
                "cost": 0.002,
            },
        ],
    )
    report = compute_usage_insights(days=30, log_dir=tmp_path)

    known = report["by_model"]["anthropic/claude-sonnet-4-6"]
    assert known["pricing_known"] is True
    # Rates come from litellm's map (sonnet-4-6 input rate is 3e-06).
    assert known["input_cost_per_token"] == 3e-06
    assert known["output_cost_per_token"] == 1.5e-05

    unknown = report["by_model"]["fictional/not-a-real-model-xyz"]
    assert unknown["pricing_known"] is False
    assert unknown["input_cost_per_token"] is None
    assert unknown["output_cost_per_token"] is None
    # Cost still summed from the logged field even when pricing is unknown.
    assert unknown["cost"] == 0.002


def test_per_tool_call_counts(tmp_path):
    """Tool-usage frequency is aggregated per tool name across the window."""
    _write(
        tmp_path,
        4,
        [
            {
                "event": "turn_start",
                "ts": _iso(1),
                "model": "anthropic/claude-sonnet-4-6",
            },
            {"event": "tool_call", "ts": _iso(1), "tool": "get_quote", "ok": True},
            {"event": "tool_call", "ts": _iso(1), "tool": "get_quote", "ok": True},
            {"event": "tool_call", "ts": _iso(1), "tool": "search_web", "ok": False},
        ],
    )
    report = compute_usage_insights(days=30, log_dir=tmp_path)
    assert report["by_tool"]["get_quote"] == 2
    assert report["by_tool"]["search_web"] == 1


def test_lookback_window_excludes_old_entries(tmp_path):
    """Entries older than the lookback window are not aggregated."""
    _write(
        tmp_path,
        5,
        [
            {
                "event": "llm_call",
                "ts": _iso(2),
                "in_tok": 10,
                "out_tok": 5,
                "cost": 0.1,
            },
            {
                "event": "llm_call",
                "ts": _iso(40),
                "in_tok": 99,
                "out_tok": 99,
                "cost": 9.9,
            },
        ],
    )
    report = compute_usage_insights(days=30, log_dir=tmp_path)
    assert report["total_cost"] == 0.1
    assert report["total_input_tokens"] == 10
    assert report["days"] == 30


def test_empty_when_no_logs(tmp_path):
    """No log files → an all-zero report, not a crash."""
    report = compute_usage_insights(days=30, log_dir=tmp_path)
    assert report["total_cost"] == 0.0
    assert report["total_input_tokens"] == 0
    assert report["by_model"] == {}
    assert report["by_tool"] == {}
    assert report["unknown_cost_calls"] == 0
