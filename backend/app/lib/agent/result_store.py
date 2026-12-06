"""Tool result handles: every result saved to disk, big ones shown as receipts (#328).

C189: three FRED calls pushed ~60KB of raw observations into the model's
context, and the agent then had to paste numbers back out to compute anything.
Now every tool result is written in full to
``~/.nirvana/results/conv_{id}/{handle}.json`` (handle = ``r1``, ``r2``, ...).
The model sees the full result only when its text is at most
``inline_max_chars()``; a bigger one becomes a short receipt (shape, date span,
a few stats, and how to load it). The agent works on the data through
``read_result`` or ``nirvana_data.result(handle)`` in Python.

Size is measured in characters, not tokens: it is model-independent and
deterministic, and the cutoff only decides inline vs receipt. Calibrate
against the provider-reported ``in_tok`` in the turn logs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.lib.agent.tool_protocol import ToolContext, ToolResult

_DEFAULT_INLINE_MAX_CHARS = 6000
# Numeric columns summarized in a receipt.
_RECEIPT_STAT_COLUMNS = 3


def inline_max_chars() -> int:
    from app.lib.config_manager import config_manager

    return int(config_manager.get("inline_result_max_chars", _DEFAULT_INLINE_MAX_CHARS))


def results_dir(conversation_id: int) -> Path:
    root = os.environ.get("NIRVANA_RESULTS_DIR")
    base = Path(root) if root else Path.home() / ".nirvana" / "results"
    return base / f"conv_{conversation_id}"


def list_handles(conversation_id: int) -> list[tuple[str, Path]]:
    d = results_dir(conversation_id)
    if not d.exists():
        return []
    files = sorted(d.glob("r*.json"), key=lambda p: int(p.stem[1:]))
    return [(p.stem, p) for p in files]


def save(conversation_id: int, tool_name: str, args: dict, result: str) -> str:
    """Write one result to disk and return its handle.

    Synchronous (no await between numbering and writing), so concurrent tool
    calls on the event loop can't take the same handle.
    """
    d = results_dir(conversation_id)
    d.mkdir(parents=True, exist_ok=True)
    handle = f"r{len(list(d.glob('r*.json'))) + 1}"
    try:
        parsed: Any = json.loads(result)
    except (TypeError, ValueError):
        parsed = result
    (d / f"{handle}.json").write_text(
        json.dumps(
            {"handle": handle, "tool": tool_name, "args": args, "result": parsed},
            default=str,
        )
    )
    return handle


def load(conversation_id: int, handle: str) -> dict | None:
    path = results_dir(conversation_id) / f"{handle}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def store(
    conversation_id: int | None, tool_name: str, args: dict, result: str
) -> tuple[str | None, str]:
    """Save ``result``; return ``(handle, what the model should see)``."""
    if conversation_id is None:
        return None, result  # nowhere to keep it: unchanged legacy behaviour
    handle = save(conversation_id, tool_name, args, result)
    if len(result) <= inline_max_chars():
        return handle, result
    return handle, receipt(handle, tool_name, args, result)


def for_model(
    conversation_id: int | None, tool_name: str, args: dict, result: str
) -> str:
    """Save ``result`` and return what the model should see in its context."""
    return store(conversation_id, tool_name, args, result)[1]


# ── receipts ─────────────────────────────────────────────────────────────


def find_rows(value: Any, depth: int = 0) -> list[dict] | None:
    """The longest list of dicts in a payload: the table, if there is one."""
    if depth > 4:
        return None
    best: list[dict] | None = None
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        best = value
    children = (
        value.values()
        if isinstance(value, dict)
        else (value if isinstance(value, list) and best is None else [])
    )
    for child in children:
        found = find_rows(child, depth + 1)
        if found is not None and (best is None or len(found) > len(best)):
            best = found
    return best


def _fmt(x: float) -> str:
    return f"{x:.4g}"


def receipt(handle: str, tool_name: str, args: dict, result: str) -> str:
    try:
        parsed: Any = json.loads(result)
    except (TypeError, ValueError):
        parsed = result
    status = "error" if isinstance(parsed, dict) and parsed.get("error") else "ok"
    lines = [
        f"[{handle} · stored in full ({len(result):,} chars) — too large to show here]",
        f"tool: {tool_name} {json.dumps(args, default=str)[:200]}",
        f"status: {status}",
    ]
    rows = find_rows(parsed)
    if rows:
        cols = list(rows[0].keys())
        lines.append(f"shape: {len(rows)} rows × {len(cols)} cols ({', '.join(cols)})")
        if "date" in cols:
            lines.append(f"span: {rows[0].get('date')} → {rows[-1].get('date')}")
        numeric = [
            c
            for c in cols
            if all(
                isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool)
                for r in rows
                if r.get(c) is not None
            )
            and any(r.get(c) is not None for r in rows)
        ][:_RECEIPT_STAT_COLUMNS]
        for c in numeric:
            vals = [r[c] for r in rows if r.get(c) is not None]
            lines.append(
                f"{c}: first {_fmt(vals[0])} · last {_fmt(vals[-1])} · "
                f"min {_fmt(min(vals))} · max {_fmt(max(vals))}"
            )
    elif isinstance(parsed, dict):
        lines.append(f"keys: {', '.join(list(parsed.keys())[:15])}")
    lines.append(
        f'use: nirvana_data.result("{handle}") in execute_python (DataFrame), or '
        f'read_result(handle="{handle}", start/end/columns/limit) to look at rows. '
        "Compute on it in Python; don't re-paste the data."
    )
    return "\n".join(lines)


# ── read_result tool ─────────────────────────────────────────────────────


async def handle_read_result(input: dict, ctx: ToolContext) -> ToolResult:
    """Return a slice of a stored result, capped at the inline size."""
    handle = str(input.get("handle", "")).strip()
    conv = getattr(ctx, "conversation_id", None)
    stored = load(conv, handle) if conv is not None and handle else None
    if stored is None:
        return ToolResult(error=f"No stored result '{handle}' in this conversation.")

    cap = inline_max_chars()
    rows = find_rows(stored["result"])
    if rows is None:
        text = json.dumps(stored["result"], default=str)
        return ToolResult(
            output={
                "handle": handle,
                "data": text[: cap - 200],
                "truncated": len(text) > cap - 200,
            }
        )

    start, end = input.get("start"), input.get("end")
    picked = [
        r
        for r in rows
        if (not start or str(r.get("date", "")) >= start)
        and (not end or str(r.get("date", "")) <= end)
    ]
    columns = input.get("columns")
    if columns:
        picked = [{c: r.get(c) for c in columns} for r in picked]
    limit = input.get("limit")
    if limit:
        picked = picked[: int(limit)]

    # Cap by the text the model actually sees (ToolResult.__str__ pretty-prints
    # with indent=2), so a read_result is never itself turned into a receipt.
    output = {
        "handle": handle,
        "total_rows": len(rows),
        "matched": len(picked),
        "returned": len(picked),
        "truncated": False,
        "rows": picked,
    }
    while len(json.dumps(output, indent=2, default=str)) > cap and output["rows"]:
        keep = max(0, int(len(output["rows"]) * 0.8))
        output["rows"] = output["rows"][:keep]
        output["returned"] = keep
        output["truncated"] = True
    return ToolResult(output=output)


READ_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "handle": {"type": "string", "description": "Result handle, e.g. r3."},
        "columns": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Only these columns.",
        },
        "start": {
            "type": "string",
            "description": "Rows with date >= this (YYYY-MM-DD).",
        },
        "end": {
            "type": "string",
            "description": "Rows with date <= this (YYYY-MM-DD).",
        },
        "limit": {"type": "integer", "description": "Max rows."},
    },
    "required": ["handle"],
}
