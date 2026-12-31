"""Aggregate usage insights from agent turn logs (issue #133).

Scans ``~/.nirvana/logs/*.jsonl`` over a lookback window and rolls up:

* total tokens (input/output) and total cost,
* per-model breakdown (tokens, cost, and pricing looked up from LiteLLM),
* per-tool call counts,
* the number of LLM calls whose cost was never recorded.

Two locked rules from #133:

* **Cost is summed from the JSONL ``cost`` field, never re-derived from token
  counts.** A logged call already carries the provider's USD figure.
* **A null cost is surfaced as "unknown", never counted as zero.** It bumps
  ``unknown_cost_calls`` so the report can say so explicitly.

Pricing for the per-model table comes from ``litellm.get_model_info`` (the
loaded model-cost map), not a hardcoded dict. An unknown model is *flagged*
(``pricing_known = False``), never guessed.

Scan-on-query for v1 — no rollup table. ``ponytail: linear scan per request;
add a rollup table only if log volume makes this slow.``
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.lib.agent.turn_logger import _as_number_or_none, _default_log_dir

logger = logging.getLogger(__name__)


def _parse_ts(value: Any) -> datetime | None:
    """Parse an ISO-8601 ``ts`` field to an aware datetime, or ``None``."""
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    # Legacy naive timestamps are treated as UTC so the window filter works.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _pricing_for(model: str) -> dict[str, Any]:
    """Look up per-token pricing for ``model`` via LiteLLM's cost map.

    Returns ``pricing_known`` plus input/output per-token rates. Falls back to
    stripping ``openrouter/`` (matching ``models.cost_per_token``). Requires
    numeric rates so ``None`` never renders as ``$0.00``.
    """
    import litellm

    candidates = [model]
    if model.startswith("openrouter/"):
        stripped = model.removeprefix("openrouter/")
        candidates.append(stripped)
        if "/" in stripped:
            candidates.append(stripped.split("/", 1)[1])

    for candidate in candidates:
        try:
            info = litellm.get_model_info(candidate)
        except Exception:
            continue
        in_rate = _as_number_or_none(info.get("input_cost_per_token"))
        out_rate = _as_number_or_none(info.get("output_cost_per_token"))
        if in_rate is not None and out_rate is not None:
            return {
                "pricing_known": True,
                "input_cost_per_token": in_rate,
                "output_cost_per_token": out_rate,
            }
    return {
        "pricing_known": False,
        "input_cost_per_token": None,
        "output_cost_per_token": None,
    }


def _new_model_bucket() -> dict[str, Any]:
    return {
        "input_tokens": 0,
        "output_tokens": 0,
        "cost": 0.0,
        "calls": 0,
        "unknown_cost_calls": 0,
    }


def compute_usage_insights(
    days: int = 30, log_dir: Path | str | None = None
) -> dict[str, Any]:
    """Aggregate token/cost/tool-usage analytics over the last ``days`` days.

    Args:
        days: Lookback window in days (default 30).
        log_dir: Override the log directory (tests inject a temp dir).

    Returns a report dict with totals, ``by_model`` (with pricing), ``by_tool``
    call counts, and ``unknown_cost_calls``.
    """
    base = Path(log_dir) if log_dir is not None else _default_log_dir()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    total_input = 0
    total_output = 0
    total_cost = 0.0
    unknown_cost_calls = 0
    by_model: dict[str, dict[str, Any]] = {}
    by_tool: dict[str, int] = {}

    report: dict[str, Any] = {
        "days": days,
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "total_cost": 0.0,
        "unknown_cost_calls": 0,
        "by_model": by_model,
        "by_tool": by_tool,
    }

    if not base.exists():
        return report

    for path in base.glob("*.jsonl"):
        # Model attribution: track model per turn_id (and latest fallback) even
        # when turn_start predates cutoff so in-window calls don't become "unknown".
        current_model: str | None = None
        turn_models: dict[str, str] = {}
        try:
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    event = entry.get("event")
                    if event == "turn_start":
                        m = entry.get("model")
                        if m:
                            current_model = m
                            tid = entry.get("turn_id")
                            if tid:
                                turn_models[tid] = m

                    ts = _parse_ts(entry.get("ts"))
                    if ts is not None and ts < cutoff:
                        continue

                    if event == "llm_call":
                        in_tok = int(_as_number_or_none(entry.get("in_tok")) or 0)
                        out_tok = int(_as_number_or_none(entry.get("out_tok")) or 0)
                        cost = _as_number_or_none(entry.get("cost"))

                        total_input += in_tok
                        total_output += out_tok

                        tid = entry.get("turn_id")
                        model_key = (
                            (turn_models.get(tid) if tid else None)
                            or current_model
                            or "unknown"
                        )
                        bucket = by_model.setdefault(model_key, _new_model_bucket())
                        bucket["input_tokens"] += in_tok
                        bucket["output_tokens"] += out_tok
                        bucket["calls"] += 1

                        if cost is None:
                            # Null cost is unknown, never summed as zero.
                            unknown_cost_calls += 1
                            bucket["unknown_cost_calls"] += 1
                        else:
                            total_cost += cost
                            bucket["cost"] += cost
                    elif event == "memory_extraction":
                        in_tok = int(_as_number_or_none(entry.get("in_tok")) or 0)
                        out_tok = int(_as_number_or_none(entry.get("out_tok")) or 0)
                        cost = _as_number_or_none(entry.get("cost"))
                        if in_tok or out_tok or cost is not None:
                            total_input += in_tok
                            total_output += out_tok
                            if cost is not None:
                                total_cost += cost
                    elif event == "tool_call":
                        tool = entry.get("tool")
                        if tool:
                            by_tool[tool] = by_tool.get(tool, 0) + 1
        except OSError:
            continue

    # Attach pricing (LiteLLM lookup) to each model bucket.
    for model_key, bucket in by_model.items():
        bucket.update(_pricing_for(model_key))

    report["total_input_tokens"] = total_input
    report["total_output_tokens"] = total_output
    report["total_cost"] = total_cost
    report["unknown_cost_calls"] = unknown_cost_calls
    return report
