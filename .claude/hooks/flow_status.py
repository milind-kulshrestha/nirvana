#!/usr/bin/env python3
"""
SessionStart hook — the soft lock-in mechanism for the Nirvana workflow.

Reads `.nirvana-flow.json` from the current project root (if present) and prints
a short banner to stdout. Claude Code injects SessionStart stdout into the new
session's context, so every fresh session opens already knowing which workflow
stage is active and the single next action — making the right path the default
without ever blocking anything.

Non-blocking by construction: always exits 0; prints nothing if there is no
state file (so it's silent in non-Nirvana repos). The canonical pipeline is:

  intake -> grill -> filed -> building -> review -> ship

Stage is advanced by the `/flow` command, never by this hook.
"""

import json
import os
import sys

STAGES = ["intake", "grill", "filed", "building", "review", "ship"]


def find_state(start):
    cur = os.path.abspath(start)
    while True:
        candidate = os.path.join(cur, ".nirvana-flow.json")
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
        # No active flow. Stay quiet, but leave a single discoverable hint.
        if os.path.isfile(os.path.join(cwd, "CLAUDE.md")):
            print(
                "[flow] No active workflow. Run /flow to start the "
                "intake -> grill -> file -> build -> ship loop."
            )
        return 0

    try:
        with open(state_path, "r", encoding="utf-8") as f:
            st = json.load(f)
    except Exception:
        return 0

    stage = st.get("stage", "?")
    issue = st.get("issue")
    epic = st.get("epic")
    branch = st.get("branch")
    title = st.get("title")
    nxt = st.get("next")

    # Render the pipeline with the current stage marked.
    rail = " -> ".join(f"[{s}]" if s == stage else s for s in STAGES)

    lines = ["[flow] Active Nirvana workflow:", f"  pipeline: {rail}"]
    ctx = []
    if title:
        ctx.append(f'"{title}"')
    if issue:
        ctx.append(f"issue #{issue}")
    if epic:
        ctx.append(f"epic #{epic}")
    if branch:
        ctx.append(f"branch {branch}")
    if ctx:
        lines.append("  context: " + " · ".join(ctx))
    if nxt:
        lines.append(f"  NEXT: {nxt}")
    lines.append("  Run /flow for the full state and to advance the stage.")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
