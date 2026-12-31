#!/usr/bin/env python3
"""Analyze nirvana agent turn logs and surface insights.

Read-only aggregator over the structured JSONL turn logs written by
``backend/app/lib/agent/turn_logger.py`` (one file per conversation at
``~/.nirvana/logs/{conversation_id}.jsonl``).  Mirrors that module's schema so
it stays in lockstep; if the logger schema changes, update both.

Surfaces four dimensions:

1. LLM calls   — cost, tokens, latency, truncations, usage gaps, costly turns.
2. Tool usage  — per-tool calls/errors/latency/permissions, retry loops.
3. Tool design — builtin tools never used, tools used but not builtin
                 (custom/MCP), builtin tools with vague schemas.
4. Shortcomings— context/overflow events, consecutive-failure streaks.

The script ONLY reports.  It does not create GitHub issues, write files, hit the
network, or touch the database.  Turning findings into issues is the job of the
``analyzing-agent-logs`` skill, which interprets this report and gates any
``gh issue create`` behind explicit user confirmation.

Usage::

    python scripts/analyze_agent_logs.py                 # markdown to stdout, all convos
    python scripts/analyze_agent_logs.py --format json   # machine-readable
    python scripts/analyze_agent_logs.py --since 2026-06-01
    python scripts/analyze_agent_logs.py --logs-dir /path/to/logs
    python scripts/analyze_agent_logs.py --cid C25       # one conversation (25.jsonl)
    python scripts/analyze_agent_logs.py --cid 25 --timeline  # chronological event trace

``--cid`` accepts ``25``, ``C25``/``c25``, or ``25.jsonl`` — all map to the file
``<logs-dir>/25.jsonl``.  ``--timeline`` (best with ``--cid``) prints an ordered
per-event trace — every ``tool_call`` with its permission decision/source, ok
flag, and error — so a focused investigation of one pain point (e.g. "the
permission window never popped up") still reads its facts from the script, not
from hand-parsing JSONL.

Stdlib only.  Tested against Python 3.8+.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------- #
# Defaults
# --------------------------------------------------------------------------- #

DEFAULT_LOGS_DIR = Path.home() / ".nirvana" / "logs"
# repo_root/scripts/analyze_agent_logs.py -> repo_root
REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_PY = REPO_ROOT / "backend" / "app" / "lib" / "agent" / "tools.py"
REGISTRY_PY = (
    REPO_ROOT / "backend" / "app" / "lib" / "agent" / "builtin_tools" / "registry.py"
)

# Heuristic thresholds (the *script* only flags; the *skill* judges).
TERSE_DESC_CHARS = 45  # tool descriptions shorter than this are "terse"
HIGH_ERROR_RATE = 0.20  # per-tool error rate worth a look
SLOW_TOOL_MS = 5000  # single-tool latency worth a look
FAILURE_STREAK = 3  # consecutive tool failures ~ breaker territory


# --------------------------------------------------------------------------- #
# Log reading
# --------------------------------------------------------------------------- #


def read_log(path: Path) -> list[dict]:
    """Parse one conversation's JSONL file. Mirrors turn_logger.read_log."""
    entries: list[dict] = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    except OSError:
        pass
    return entries


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except (ValueError, TypeError):
        return None


def normalize_cid(raw: str) -> str:
    """Map a user-facing conversation ref to a log-file stem.

    Accepts ``25``, ``C25``/``c25``, or ``25.jsonl`` -> ``"25"``.
    """
    s = raw.strip()
    if s.lower().endswith(".jsonl"):
        s = s[: -len(".jsonl")]
    if s[:1] in ("c", "C"):
        s = s[1:]
    return s


def available_cids(logs_dir: Path) -> list[str]:
    """Stems of every log file in the dir (for error messages)."""
    if not logs_dir.exists():
        return []
    return sorted(p.stem for p in logs_dir.glob("*.jsonl"))


def load_conversations(
    logs_dir: Path, since: datetime | None, only_cid: str | None = None
) -> list[dict]:
    """Return [{cid, path, events}] for each *.jsonl, filtered by --since/--cid.

    A conversation is included if any event timestamp is >= since.  When
    ``only_cid`` is given, only the file whose stem matches it is loaded.
    """
    convos: list[dict] = []
    if not logs_dir.exists():
        return convos
    for path in sorted(logs_dir.glob("*.jsonl")):
        if only_cid is not None and path.stem != only_cid:
            continue
        events = read_log(path)
        if not events:
            continue
        if since is not None:
            keep = any(
                (dt := _parse_ts(e.get("ts"))) is not None and dt >= since
                for e in events
            )
            if not keep:
                continue
        try:
            cid: Any = int(path.stem)
        except ValueError:
            cid = path.stem
        convos.append({"cid": cid, "path": str(path), "events": events})
    return convos


# --------------------------------------------------------------------------- #
# Stats helpers
# --------------------------------------------------------------------------- #


def percentile(values: list[float], p: float) -> float | None:
    """Linear-interpolation percentile (p in 0..1). None if empty."""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * p
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] * (hi - k) + s[hi] * (k - lo)


def _round(x: float | None, n: int = 2) -> float | None:
    return round(x, n) if isinstance(x, (int, float)) else x


# --------------------------------------------------------------------------- #
# Builtin tool schema (for the design audit) — AST, no imports, no side effects
# --------------------------------------------------------------------------- #


def load_builtin_tool_defs() -> list[dict] | None:
    """Extract builtin tool definitions from tools.py + registry.py via AST."""
    if not TOOLS_PY.exists():
        return None
    defs: list[dict] | None = None
    try:
        tree = ast.parse(TOOLS_PY.read_text())
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "TOOL_DEFINITIONS":
                    try:
                        defs = list(ast.literal_eval(node.value))
                    except (ValueError, SyntaxError):
                        return None
    if defs is None:
        return None

    # Also discover composite & builtin tools registered directly in registry.py
    # (e.g. watchlist, stocks, macro, filings, workspace, alerts, read_result,
    # delegate_task, skill_manage) so they aren't misclassified as custom/MCP.
    known = {d.get("name") for d in defs}
    if REGISTRY_PY.exists():
        try:
            reg_tree = ast.parse(REGISTRY_PY.read_text())
            for node in ast.walk(reg_tree):
                if isinstance(node, ast.Call):
                    fn_name = (
                        node.func.id
                        if isinstance(node.func, ast.Name)
                        else getattr(node.func, "attr", "")
                    )
                    if fn_name in ("Tool", "build_delegate_task_tool"):
                        if fn_name == "build_delegate_task_tool":
                            if "delegate_task" not in known:
                                defs.append(
                                    {
                                        "name": "delegate_task",
                                        "description": "Delegate research to isolated read-only subagents.",
                                        "input_schema": {},
                                    }
                                )
                                known.add("delegate_task")
                            continue
                        name_val = None
                        desc_val = ""
                        for kw in node.keywords:
                            if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                                name_val = kw.value.value
                            elif kw.arg == "description" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                                desc_val = kw.value.value
                        if name_val and name_val not in known:
                            defs.append(
                                {
                                    "name": name_val,
                                    "description": desc_val or f"Builtin tool {name_val} registered via registry.py.",
                                    "input_schema": {},
                                }
                            )
                            known.add(name_val)
        except (OSError, SyntaxError):
            pass
    return defs


def audit_schema(defn: dict) -> list[str]:
    """Return a list of schema-quality problems for one builtin tool."""
    problems: list[str] = []
    desc = (defn.get("description") or "").strip()
    if not desc:
        problems.append("missing description")
    elif len(desc) < TERSE_DESC_CHARS:
        problems.append(f"terse description ({len(desc)} chars)")
    schema = defn.get("input_schema") or {}
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    for pname, pspec in props.items():
        pdesc = (pspec or {}).get("description", "")
        if pname in required and not pdesc:
            problems.append(f"required param '{pname}' undocumented")
    return problems


# --------------------------------------------------------------------------- #
# Aggregation
# --------------------------------------------------------------------------- #


def analyze(convos: list[dict]) -> dict:
    report: dict[str, Any] = {}

    # --- scope ---
    all_ts = [
        dt
        for c in convos
        for e in c["events"]
        if (dt := _parse_ts(e.get("ts"))) is not None
    ]
    turn_starts = [
        e for c in convos for e in c["events"] if e.get("event") == "turn_start"
    ]
    report["scope"] = {
        "conversations": len(convos),
        "turns": len(turn_starts),
        "cids": [c["cid"] for c in convos],
        "first_ts": min(all_ts).isoformat() if all_ts else None,
        "last_ts": max(all_ts).isoformat() if all_ts else None,
    }

    # --- LLM calls ---
    llm_calls = [e for c in convos for e in c["events"] if e.get("event") == "llm_call"]
    by_model: dict[str, dict] = defaultdict(
        lambda: {"calls": 0, "in_tok": 0, "out_tok": 0, "cost": 0.0}
    )
    # map (cid, turn_id) -> model from turn_start so multi-model convos stay accurate
    turn_model: dict[tuple[Any, Any], str] = {}
    cid_model: dict[Any, str] = {}
    for c in convos:
        for e in c["events"]:
            if e.get("event") == "turn_start" and e.get("model"):
                cid_model[c["cid"]] = e["model"]
                if e.get("turn_id"):
                    turn_model[(c["cid"], e["turn_id"])] = e["model"]

    total_in = total_out = 0
    total_cost = 0.0
    durations: list[float] = []
    truncations = 0
    usage_missing = 0
    for c in convos:
        for e in c["events"]:
            if e.get("event") != "llm_call":
                continue
            model = (
                turn_model.get((c["cid"], e.get("turn_id")))
                or cid_model.get(c["cid"], "unknown")
            )
            itok = e.get("in_tok") or 0
            otok = e.get("out_tok") or 0
            raw_cost = e.get("cost")
            cost = float(raw_cost) if isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool) else 0.0
            total_in += itok
            total_out += otok
            total_cost += cost
            if e.get("dur_ms") is not None:
                durations.append(e["dur_ms"])
            if e.get("finish") == "length":
                truncations += 1
            if itok == 0 and otok == 0 and e.get("status") != "interrupted":
                usage_missing += 1
            m = by_model[model]
            m["calls"] += 1
            m["in_tok"] += itok
            m["out_tok"] += otok
            m["cost"] += cost

    # cost per turn (from turn_end, which carries cumulative per-turn totals)
    turn_ends = [
        (c["cid"], e)
        for c in convos
        for e in c["events"]
        if e.get("event") == "turn_end"
    ]
    costly_turns = sorted(
        (
            {
                "cid": cid,
                "cost": e.get("cost"),
                "iters": e.get("iters"),
                "tools": e.get("tools"),
                "in_tok": e.get("in_tok"),
                "out_tok": e.get("out_tok"),
            }
            for cid, e in turn_ends
        ),
        key=lambda d: (d["cost"] or 0),
        reverse=True,
    )[:5]
    iters = [e.get("iters") or 0 for _, e in turn_ends]

    report["llm"] = {
        "llm_calls": len(llm_calls),
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "input_output_ratio": _round(total_in / total_out, 1) if total_out else None,
        "total_cost_usd": _round(total_cost, 4),
        "latency_ms_p50": _round(percentile(durations, 0.5)),
        "latency_ms_p95": _round(percentile(durations, 0.95)),
        "latency_ms_max": max(durations) if durations else None,
        "truncated_responses": truncations,
        "usage_missing_calls": usage_missing,
        "iters_per_turn_max": max(iters) if iters else None,
        "by_model": {
            k: {**v, "cost": _round(v["cost"], 4)} for k, v in by_model.items()
        },
        "costliest_turns": costly_turns,
    }

    # --- Tool usage ---
    tstats: dict[str, dict] = {}
    observed_tools: set[str] = set()
    # retry/duplicate detection: per cid, (tool, json(input)) seen >1
    dup_calls: list[dict] = []
    # consecutive-failure streaks per cid (breaker proxy)
    streaks: list[dict] = []

    for c in convos:
        seen_inputs: Counter = Counter()
        cur_streak = 0
        max_streak = 0
        streak_tool = None
        for e in c["events"]:
            if e.get("event") != "tool_call":
                continue
            tool = e.get("tool", "?")
            observed_tools.add(tool)
            st = tstats.setdefault(
                tool,
                {
                    "calls": 0,
                    "errors": 0,
                    "durations": [],
                    "errmsgs": Counter(),
                    "perm": Counter(),
                    "perm_source": Counter(),
                    "cids": set(),
                },
            )
            st["calls"] += 1
            st["cids"].add(c["cid"])
            ok = e.get("ok", True)
            if e.get("dur_ms") is not None:
                st["durations"].append(e["dur_ms"])
            if e.get("perm"):
                st["perm"][e["perm"]] += 1
            if e.get("perm_source"):
                st["perm_source"][e["perm_source"]] += 1
            if not ok:
                st["errors"] += 1
                if e.get("error"):
                    st["errmsgs"][str(e["error"])[:120]] += 1
                cur_streak += 1
                if cur_streak > max_streak:
                    max_streak = cur_streak
                    streak_tool = tool
            else:
                cur_streak = 0
            # duplicate detection
            key = (tool, json.dumps(e.get("input", {}), sort_keys=True, default=str))
            seen_inputs[key] += 1
        for (tool, inp), n in seen_inputs.items():
            if n > 1:
                dup_calls.append(
                    {
                        "cid": c["cid"],
                        "tool": tool,
                        "count": n,
                        "input": json.loads(inp) if inp else {},
                    }
                )
        if max_streak >= FAILURE_STREAK:
            streaks.append({"cid": c["cid"], "tool": streak_tool, "streak": max_streak})

    tool_table = []
    for tool, st in sorted(tstats.items(), key=lambda kv: kv[1]["calls"], reverse=True):
        err_rate = st["errors"] / st["calls"] if st["calls"] else 0
        tool_table.append(
            {
                "tool": tool,
                "calls": st["calls"],
                "errors": st["errors"],
                "error_rate": _round(err_rate, 2),
                "latency_ms_p50": _round(percentile(st["durations"], 0.5)),
                "latency_ms_p95": _round(percentile(st["durations"], 0.95)),
                "conversations": len(st["cids"]),
                "top_errors": st["errmsgs"].most_common(3),
                "perm": dict(st["perm"]),
                "perm_source": dict(st["perm_source"]),
                "flags": _tool_flags(err_rate, st),
            }
        )

    report["tools"] = {
        "table": tool_table,
        "duplicate_calls": sorted(dup_calls, key=lambda d: d["count"], reverse=True),
        "failure_streaks": streaks,
        "batch_averaged_durations": detect_batch_averaged_durations(convos),
        "observed": sorted(observed_tools),
    }

    # --- Tool design ---
    defs = load_builtin_tool_defs()
    design: dict[str, Any] = {"builtin_schema_available": defs is not None}
    if defs is not None:
        builtin_names = {d["name"] for d in defs}
        design["builtin_never_used"] = sorted(builtin_names - observed_tools)
        design["used_not_builtin"] = sorted(observed_tools - builtin_names)
        vague = []
        for d in defs:
            probs = audit_schema(d)
            if probs:
                vague.append({"tool": d["name"], "problems": probs})
        design["vague_schemas"] = vague
        design["note"] = (
            "builtin_never_used only covers the static builtin registry; custom "
            "agents/MCP register tools under other names (see used_not_builtin). "
            "Small log samples make 'never used' weak evidence."
        )
    report["design"] = design

    # --- Shortcomings ---
    ctx_events = Counter()
    for c in convos:
        for e in c["events"]:
            if e.get("event") == "context_event":
                ctx_events[e.get("kind", "?")] += 1
    report["shortcomings"] = {
        "context_events": dict(ctx_events),
        "failure_streaks": streaks,
        "usage_missing_calls": usage_missing,
        "truncated_responses": truncations,
    }

    return report


def _tool_flags(err_rate: float, st: dict) -> list[str]:
    flags = []
    if err_rate >= HIGH_ERROR_RATE and st["calls"] >= 2:
        flags.append(f"high_error_rate({err_rate:.0%})")
    p95 = percentile(st["durations"], 0.95)
    if p95 is not None and p95 >= SLOW_TOOL_MS:
        flags.append(f"slow(p95={int(p95)}ms)")
    return flags


def detect_batch_averaged_durations(convos: list[dict]) -> list[dict]:
    """Find iterations where >=2 distinct tools share one nonzero dur_ms.

    This is the fingerprint of harness.py allocating ``batch_elapsed_ms //
    len(results)`` to every tool in a parallel batch — real per-tool latency is
    lost, so the logs can't tell which read was slow.
    """
    out: list[dict] = []
    for c in convos:
        by_iter: dict[Any, list[tuple[str, int]]] = defaultdict(list)
        for e in c["events"]:
            if e.get("event") == "tool_call" and e.get("dur_ms"):
                by_iter[e.get("iter")].append((e.get("tool", "?"), e["dur_ms"]))
        for it, pairs in by_iter.items():
            tools = {t for t, _ in pairs}
            durs = {d for _, d in pairs}
            if len(tools) >= 2 and len(durs) == 1:
                out.append(
                    {
                        "cid": c["cid"],
                        "iter": it,
                        "tools": sorted(tools),
                        "dur_ms": next(iter(durs)),
                    }
                )
    return out


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def render_markdown(r: dict) -> str:
    out: list[str] = []
    w = out.append
    s = r["scope"]
    w("# Nirvana agent log analysis\n")
    w(
        f"**Scope:** {s['conversations']} conversations "
        f"(cids: {', '.join(map(str, s['cids']))}), {s['turns']} turns.  "
    )
    w(f"**Window:** {s['first_ts']} → {s['last_ts']}\n")

    if s["conversations"] == 0:
        w("\n_No logs found. Has the agent been run, and is the logs dir correct?_\n")
        return "\n".join(out)

    llm = r["llm"]
    w("## LLM calls\n")
    w(
        f"- LLM calls: **{llm['llm_calls']}**, cost: **${llm['total_cost_usd']}**, "
        f"in/out tokens: {llm['total_input_tokens']:,}/{llm['total_output_tokens']:,} "
        f"(ratio {llm['input_output_ratio']}:1)"
    )
    w(
        f"- Latency ms p50/p95/max: {llm['latency_ms_p50']}/{llm['latency_ms_p95']}/{llm['latency_ms_max']}"
    )
    w(f"- Truncated responses (finish=length): **{llm['truncated_responses']}**  ")
    w(
        f"- LLM calls with no usage reported (in=out=0): **{llm['usage_missing_calls']}**"
    )
    w("\n  By model:")
    for m, v in llm["by_model"].items():
        w(
            f"  - `{m}`: {v['calls']} calls, ${v['cost']}, "
            f"{v['in_tok']:,}/{v['out_tok']:,} tok"
        )
    w("\n  Costliest turns:")
    for t in llm["costliest_turns"]:
        w(
            f"  - cid {t['cid']}: ${t['cost']}, {t['iters']} iters, {t['tools']} tools, "
            f"{t['in_tok']}/{t['out_tok']} tok"
        )

    w("\n## Tool usage\n")
    w("| tool | calls | errors | err% | p50ms | p95ms | convos | flags |")
    w("|---|--:|--:|--:|--:|--:|--:|---|")
    for t in r["tools"]["table"]:
        w(
            f"| `{t['tool']}` | {t['calls']} | {t['errors']} | "
            f"{int((t['error_rate'] or 0) * 100)}% | {t['latency_ms_p50']} | "
            f"{t['latency_ms_p95']} | {t['conversations']} | "
            f"{', '.join(t['flags']) or '—'} |"
        )
    # error detail
    errs = [t for t in r["tools"]["table"] if t["errors"]]
    if errs:
        w("\n  Top errors:")
        for t in errs:
            for msg, n in t["top_errors"]:
                w(f"  - `{t['tool']}` ×{n}: {msg}")
    dups = r["tools"]["duplicate_calls"]
    if dups:
        w("\n  Duplicate calls (same tool + identical input in one conversation):")
        for d in dups[:10]:
            w(
                f"  - cid {d['cid']}: `{d['tool']}` ×{d['count']}  input={json.dumps(d['input'])[:80]}"
            )
    if r["tools"]["failure_streaks"]:
        w("\n  Consecutive-failure streaks (breaker territory):")
        for st in r["tools"]["failure_streaks"]:
            w(f"  - cid {st['cid']}: `{st['tool']}` failed {st['streak']}× in a row")
    batched = r["tools"]["batch_averaged_durations"]
    if batched:
        w("\n  Batch-averaged durations (per-tool latency lost; harness.py:597):")
        for b in batched:
            w(
                f"  - cid {b['cid']} iter {b['iter']}: {', '.join(f'`{t}`' for t in b['tools'])} "
                f"all logged {b['dur_ms']}ms"
            )

    d = r["design"]
    w("\n## Tool design\n")
    if not d["builtin_schema_available"]:
        w(
            "_Could not load builtin tool schemas (tools.py not found); design audit skipped._"
        )
    else:
        w(
            f"- Builtin tools never observed in these logs: "
            f"{', '.join(f'`{x}`' for x in d['builtin_never_used']) or '—'}"
        )
        w(
            f"- Tools used but NOT in builtin registry (custom agent / MCP): "
            f"{', '.join(f'`{x}`' for x in d['used_not_builtin']) or '—'}"
        )
        if d["vague_schemas"]:
            w("- Builtin tools with vague schemas:")
            for v in d["vague_schemas"]:
                w(f"  - `{v['tool']}`: {'; '.join(v['problems'])}")
        else:
            w(
                "- Builtin schemas: no vague-description/undocumented-param issues found."
            )
        w(f"\n  _{d['note']}_")

    sc = r["shortcomings"]
    w("\n## Shortcomings\n")
    w(f"- context/overflow/breaker events logged: {sc['context_events'] or '—'}")
    w(
        f"- LLM calls missing usage: {sc['usage_missing_calls']}; "
        f"truncated responses: {sc['truncated_responses']}"
    )
    w(
        "\n---\n_Generated by `scripts/analyze_agent_logs.py` — numbers come straight "
        "from the logs. Do not invent metrics not shown above._"
    )
    return "\n".join(out)


def render_timeline(convos: list[dict]) -> str:
    """Chronological per-event trace for focused single-conversation debugging.

    Prints, in log order, each turn boundary, llm_call, tool_call (with its
    permission decision + source + ok flag + error), and context_event.  This is
    the script-of-record for pain-point investigations — read perm/perm_source
    here, do not eyeball the raw JSONL.
    """
    out: list[str] = []
    w = out.append
    for c in convos:
        w(f"# Timeline — cid {c['cid']}  ({c['path']})\n")
        for e in c["events"]:
            ev = e.get("event")
            ts = e.get("ts", "")
            if ev == "turn_start":
                w(
                    f"[{ts}] turn_start model={e.get('model')} agent={e.get('agent_slug', '-')}"
                )
            elif ev == "llm_call":
                w(
                    f"  · llm_call iter={e.get('iter')} "
                    f"in/out={e.get('in_tok')}/{e.get('out_tok')} "
                    f"finish={e.get('finish')} dur={e.get('dur_ms')}ms"
                )
            elif ev == "tool_call":
                line = (
                    f"  · tool_call iter={e.get('iter')} {e.get('tool')} "
                    f"ok={e.get('ok', True)} perm={e.get('perm', '-')} "
                    f"perm_source={e.get('perm_source', '-')}"
                )
                if e.get("input") is not None:
                    line += f" input={json.dumps(e.get('input'), default=str)[:80]}"
                if e.get("error"):
                    line += f" error={str(e['error'])[:100]}"
                w(line)
            elif ev == "context_event":
                details = [
                    f"{k}={e[k]}"
                    for k in (
                        "outcome",
                        "failure_class",
                        "error_type",
                        "status_code",
                        "phase",
                        "in_flight",
                    )
                    if e.get(k) is not None
                ]
                suffix = (" " + " ".join(details)) if details else ""
                w(f"  · context_event kind={e.get('kind')}{suffix}")
            elif ev == "verify_analysis":
                w(
                    f"  · verify_analysis passed={e.get('passed')} "
                    f"repaired={e.get('repaired')} failed_checks={e.get('failed_checks')}"
                )
            elif ev == "memory_extraction":
                w(
                    f"  · memory_extraction kind={e.get('kind')} outcome={e.get('outcome')} "
                    f"in/out={e.get('in_tok')}/{e.get('out_tok')} cost=${e.get('cost')} dur={e.get('dur_ms')}ms"
                )
            elif ev == "turn_end":
                w(
                    f"[{ts}] turn_end iters={e.get('iters')} tools={e.get('tools')} "
                    f"cost=${e.get('cost')}"
                )
        w("")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--logs-dir",
        type=Path,
        default=DEFAULT_LOGS_DIR,
        help=f"Turn-log directory (default: {DEFAULT_LOGS_DIR})",
    )
    ap.add_argument(
        "--since",
        type=str,
        default=None,
        help="Only include conversations with events on/after this "
        "ISO date (e.g. 2026-06-01).",
    )
    ap.add_argument(
        "--format",
        choices=["md", "json"],
        default="md",
        help="Output format (default: md).",
    )
    ap.add_argument(
        "--cid",
        type=str,
        default=None,
        help="Limit to a single conversation (e.g. 25, C25, 25.jsonl). "
        "Maps to <logs-dir>/<cid>.jsonl.",
    )
    ap.add_argument(
        "--timeline",
        action="store_true",
        help="Print a chronological per-event trace (perm decisions, tools, "
        "errors) for focused investigation. Best paired with --cid.",
    )
    args = ap.parse_args(argv)

    since = None
    if args.since:
        since = _parse_ts(args.since)
        if since is None:
            print(f"error: could not parse --since '{args.since}'", file=sys.stderr)
            return 2
        if since.tzinfo is None:
            since = since.replace(tzinfo=timezone.utc)

    only_cid = normalize_cid(args.cid) if args.cid else None
    convos = load_conversations(args.logs_dir, since, only_cid)

    if only_cid is not None and not convos:
        avail = available_cids(args.logs_dir)
        print(
            f"error: no conversation '{only_cid}' in {args.logs_dir}. "
            f"Available: {', '.join(avail) or '(none)'}",
            file=sys.stderr,
        )
        return 2

    report = analyze(convos)
    report["_meta"] = {
        "logs_dir": str(args.logs_dir),
        "since": since.isoformat() if since else None,
        "cid": only_cid,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    if args.format == "json":
        if args.timeline:
            report["timeline"] = [
                {"cid": c["cid"], "events": c["events"]} for c in convos
            ]
        print(json.dumps(report, indent=2, default=str))
    else:
        if args.timeline:
            print(render_timeline(convos))
            print()
        print(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
