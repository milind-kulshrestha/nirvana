#!/usr/bin/env python3
"""
SessionStart hook — keeps an active `/loop` swarm visible across sessions.

Reads `.nirvana-loop.json` from the current project root (if present) and prints
a short swarm dashboard to stdout. Claude Code injects SessionStart stdout into
the new session's context, so a fresh session opens already knowing how many
issues are building / queued / shipped / blocked and the single next action —
even after a `/clear`.

Non-blocking by construction: always exits 0; prints nothing if there is no
state file (silent in non-Nirvana repos) or if the swarm is idle. The phase
pipeline is:

  intake -> swarming -> review -> idle

Phases are advanced by the `/loop` command, never by this hook. Coexists with
`flow_status.py`; the two banners are independent.
"""

import json
import os
import sys


def find_state(start):
    cur = os.path.abspath(start)
    while True:
        candidate = os.path.join(cur, ".nirvana-loop.json")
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
        # No swarm state. Stay silent (the flow banner carries the default hint).
        return 0

    try:
        with open(state_path, "r", encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        return 0

    phase = st.get("phase", "idle")
    if phase == "idle":
        return 0

    items = st.get("items", {}) or {}
    queue = st.get("queue", []) or []

    # Bucket items by status for the count line.
    buckets = {"building": [], "pr-open": [], "blocked": [], "tests-green": []}
    for num, it in items.items():
        status = (it or {}).get("status")
        if status in buckets:
            buckets[status].append(num)

    queued = len(queue)
    building = buckets["building"]
    pr_open = buckets["pr-open"]
    blocked = buckets["blocked"]

    lines = [f"[loop] Swarm active (phase: {phase}):"]
    counts = (
        f"  building: {len(building)}   queued: {queued}   "
        f"pr-open: {len(pr_open)}   blocked: {len(blocked)}"
    )
    if building:
        counts += "   →  " + " ".join(f"#{n}" for n in sorted(building, key=str))
    lines.append(counts)

    for num in sorted(blocked, key=str):
        note = (items.get(num) or {}).get("note") or "no reason recorded"
        lines.append(f"  blocked: #{num} — {note}")

    lines.append("  NEXT: run /loop status to refresh, or /loop done once PRs merge.")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
