#!/usr/bin/env python3
"""
SessionStart hook — keeps an active `/factory` line visible across sessions.

Reads `.nirvana-factory.json` from the current project root (if present) and
prints a short line dashboard to stdout, which Claude Code injects into the new
session's context. A fresh session opens already knowing which epic is on the
line, the phase, the story counts, and the single next action — even after a
`/clear`.

Non-blocking by construction: always exits 0; prints nothing if there is no
state file (silent in non-Nirvana repos) or the line is idle. The phase
pipeline is:

  brief -> testing -> draining -> review -> idle

Phases are advanced by the `/factory` command, never by this hook. Coexists
with `flow_status.py` and `loop_status.py`; the banners are independent.
"""

import json
import os
import sys

NEXT_BY_PHASE = {
    "brief": "review the brief above, answer any open questions, then /factory go.",
    "testing": "test gate is not green — fix on main via /flow, then /factory go.",
    "draining": "run /factory status to refresh the drain.",
    "review": "review the draft PRs; /factory done once they merge.",
}


def find_state(start):
    cur = os.path.abspath(start)
    while True:
        candidate = os.path.join(cur, ".nirvana-factory.json")
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    cwd = data.get("cwd") or os.getcwd()

    state_path = find_state(cwd)
    if not state_path:
        return 0

    try:
        with open(state_path, "r", encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        return 0

    phase = st.get("phase", "idle")
    if phase == "idle":
        return 0

    epic = st.get("epic")
    epic_title = st.get("epic_title") or ""
    items = st.get("items", {}) or {}
    queue = st.get("queue", []) or []

    buckets = {"building": [], "pr-open": [], "blocked": [], "failed": []}
    for num, it in items.items():
        status = (it or {}).get("status")
        if status in buckets:
            buckets[status].append(num)

    lines = [f"[factory] Line active — epic #{epic} {epic_title} (phase: {phase}):"]
    counts = (
        f"  building: {len(buckets['building'])}   queued: {len(queue)}   "
        f"pr-open: {len(buckets['pr-open'])}   blocked: {len(buckets['blocked'])}   "
        f"failed: {len(buckets['failed'])}"
    )
    if buckets["building"]:
        counts += "   →  " + " ".join(
            f"#{n}" for n in sorted(buckets["building"], key=str)
        )
    lines.append(counts)

    gate = st.get("test_gate") or {}
    if gate:
        lines.append(
            f"  test gate: backend {gate.get('backend', 'pending')} · "
            f"frontend {gate.get('frontend', 'pending')}"
        )

    for status in ("blocked", "failed"):
        for num in sorted(buckets[status], key=str):
            note = (items.get(num) or {}).get("note") or "no reason recorded"
            lines.append(f"  {status}: #{num} — {note}")

    lines.append(f"  NEXT: {NEXT_BY_PHASE.get(phase, 'run /factory to orient.')}")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
