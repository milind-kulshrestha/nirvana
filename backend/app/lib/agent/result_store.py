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
import re
from pathlib import Path
from typing import Any

from app.lib.agent.tool_protocol import ToolContext, ToolResult

_HANDLE_RE = re.compile(r"^r\d+$")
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
    files = sorted(
        (p for p in d.glob("r*.json") if _HANDLE_RE.match(p.stem)),
        key=lambda p: int(p.stem[1:]),
    )
    return [(p.stem, p) for p in files]


def save(conversation_id: int, tool_name: str, args: dict, result: str) -> str:
    """Write one result to disk atomically and return its handle.

    Uses ``max(existing) + 1`` with ``O_CREAT | O_EXCL`` so concurrent threads
    or processes cannot collide on the same handle number or overwrite an
    earlier handle after deletions.
    """
    d = results_dir(conversation_id)
    d.mkdir(parents=True, exist_ok=True)
    try:
        parsed: Any = json.loads(result)
    except (TypeError, ValueError):
        parsed = result

    next_num = (
        max(
            (int(p.stem[1:]) for p in d.glob("r*.json") if _HANDLE_RE.match(p.stem)),
            default=0,
        )
        + 1
    )
    while True:
        handle = f"r{next_num}"
        target = d / f"{handle}.json"
        payload = json.dumps(
            {"handle": handle, "tool": tool_name, "args": args, "result": parsed},
            default=str,
        )
        try:
            fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            next_num += 1
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        return handle


def load(conversation_id: int, handle: str) -> dict | None:
    if not isinstance(handle, str) or not _HANDLE_RE.match(handle):
        return None
    base = results_dir(conversation_id).resolve()
    path = (base / f"{handle}.json").resolve()
    if path.parent != base or not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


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


_DATE_COL_CANDIDATES = (
    "date",
    "filed_date",
    "filing_date",
    "fiscalDateEnding",
    "period",
    "published_at",
    "event_date",
)


def _date_column(rows: list[dict]) -> str:
    if not rows:
        return "date"
    keys = rows[0].keys()
    for candidate in _DATE_COL_CANDIDATES:
        if candidate in keys:
            return candidate
    return "date"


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
        offset = max(0, int(input.get("offset") or 0))
        slice_text = text[offset:]
        # Bound serialized ToolResult JSON (indent=2 escapes quotes/newlines)
        # strictly under ``cap`` so read_result is never re-spilled as a receipt.
        lo, hi = 0, min(len(slice_text), max(100, cap - 200))
        best = ""
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = {
                "handle": handle,
                "offset": offset,
                "total_chars": len(text),
                "data": slice_text[:mid],
                "truncated": (offset + mid) < len(text),
            }
            if len(json.dumps(cand, indent=2, default=str)) <= cap:
                best = slice_text[:mid]
                lo = mid + 1
            else:
                hi = mid - 1
        return ToolResult(
            output={
                "handle": handle,
                "offset": offset,
                "total_chars": len(text),
                "data": best,
                "truncated": (offset + len(best)) < len(text),
            }
        )

    start, end = input.get("start"), input.get("end")
    date_col = _date_column(rows)
    picked = [
        r
        for r in rows
        if (not start or str(r.get(date_col, "")) >= start)
        and (not end or str(r.get(date_col, "")) <= end)
    ]
    columns = input.get("columns")
    if columns:
        picked = [{c: r.get(c) for c in columns} for r in picked]
    limit = input.get("limit")
    if limit:
        picked = picked[: int(limit)]

    def _build_output(subset: list[dict], truncated: bool) -> dict:
        return {
            "handle": handle,
            "total_rows": len(rows),
            "matched": len(picked),
            "returned": len(subset),
            "truncated": truncated,
            "rows": subset,
        }

    # Cap by the text the model actually sees (ToolResult.__str__ pretty-prints
    # with indent=2). Binary-search row count to avoid O(N) re-serializations.
    output = _build_output(picked, False)
    if len(json.dumps(output, indent=2, default=str)) > cap and picked:
        lo, hi = 1, len(picked)
        best_n = 1
        while lo <= hi:
            mid = (lo + hi) // 2
            cand = _build_output(picked[:mid], True)
            if len(json.dumps(cand, indent=2, default=str)) <= cap:
                best_n = mid
                lo = mid + 1
            else:
                hi = mid - 1
        subset = picked[:best_n]
        # If even a single row exceeds cap, truncate long string fields inside it
        # rather than returning 0 rows.
        if best_n == 1 and len(json.dumps(_build_output(subset, True), indent=2, default=str)) > cap:
            trimmed = {
                k: (v[:500] + "…" if isinstance(v, str) and len(v) > 500 else v)
                for k, v in subset[0].items()
            }
            subset = [trimmed]
        output = _build_output(subset, best_n < len(picked) or subset != picked[:best_n])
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
        "offset": {
            "type": "integer",
            "description": "Character offset for paginating non-tabular results.",
        },
    },
    "required": ["handle"],
}
