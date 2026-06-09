#!/usr/bin/env python3
"""Orchestrator for the `/now-what` workflow.

Three subcommands:

  gather   Walks git state, locates the plan, scans TODO/FIXME hits in modified
           files, and prints a JSON blob to stdout. The slash command injects
           this back into the agent as raw context, then asks the model to
           synthesise the judgment fields (summary, actions, risks, etc.).

  render   Reads a JSON blob (the synthesised report context) from --input or
           stdin, substitutes it into `docs/templates/now-what/report.html`,
           drops conditional sections, writes the populated HTML to disk, and
           prints the saved path.

  send     Reads an HTML file (--input or stdin) and sends it as the body of an
           email with content-type text/html. Tries sendmail → msmtp → keeps
           the file on disk and prints a fallback message.

Stdlib only. Designed to be invoked from `.claude/commands/now-what.md`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = PROJECT_ROOT / "docs" / "templates" / "now-what" / "report.html"
REPORTS_DIR = PROJECT_ROOT / "reports"

ACTION_CHIP_COLORS = {
    "Edit":   {"bg": "#fef6e7", "fg": "#8a5a00"},
    "New":    {"bg": "#eaf8ed", "fg": "#1d7a3a"},
    "Delete": {"bg": "#fef0ef", "fg": "#c62820"},
    "Move":   {"bg": "#f5f5f5", "fg": "#525252"},
    "Read":   {"bg": "#f5f5f5", "fg": "#525252"},
}

SEVERITY_COLORS = {
    "Blocker": {"color": "#ff3b30", "bg": "#fef0ef", "fg": "#c62820"},
    "Watch":   {"color": "#ff9500", "bg": "#fff4e6", "fg": "#a35d00"},
    "Open Q":  {"color": "#f59e0b", "bg": "#fef6e7", "fg": "#8a5a00"},
}

TREE_CLEAN = {"bg": "#eaf8ed", "fg": "#1d7a3a"}
TREE_DIRTY = {"bg": "#fef0ef", "fg": "#c62820"}


def run(cmd: list[str], cwd: Path | None = None) -> str:
    """Run a command, capture stdout, swallow errors → empty string."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd or PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.stdout.strip()
    except (FileNotFoundError, OSError):
        return ""


# ----------------------------------------------------------------------------
# gather
# ----------------------------------------------------------------------------

PLAN_CANDIDATES = [
    "docs/project/status.md",
    "docs/status.md",
    "docs/PROJECT_STATUS.md",
    "PLAN.md",
    "TODO.md",
    "ROADMAP.md",
]

TODO_PATTERN = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b[:\s]?(.*)", re.IGNORECASE)


def gather() -> dict[str, Any]:
    branch = run(["git", "branch", "--show-current"]) or "(detached)"
    short_sha = run(["git", "rev-parse", "--short", "HEAD"]) or "—"
    full_sha = run(["git", "rev-parse", "HEAD"]) or "—"

    # Ahead / behind vs origin/main, falling back to main if no remote.
    base = "origin/main"
    if not run(["git", "rev-parse", "--verify", base]):
        base = "main"
    ahead = run(["git", "rev-list", "--count", f"{base}..HEAD"]) or "0"
    behind = run(["git", "rev-list", "--count", f"HEAD..{base}"]) or "0"

    tracked_changed = [f for f in run(["git", "diff", "--name-only", "HEAD"]).splitlines() if f]
    untracked = [f for f in run(["git", "ls-files", "--others", "--exclude-standard"]).splitlines() if f]
    modified_files = tracked_changed + untracked
    is_clean = len(modified_files) == 0

    shortstat = run(["git", "diff", "--shortstat", "HEAD"])
    files_changed, lines_added, lines_removed = _parse_shortstat(shortstat)

    recent_commits = []
    log = run(["git", "log", "--pretty=%h%x09%s", "-5"])
    for line in log.splitlines():
        sha, _, subject = line.partition("\t")
        if sha:
            recent_commits.append({"sha": sha, "message": subject})

    todos = _scan_todos(modified_files)

    plan_source: str | None = None
    plan_excerpt: str | None = None
    for candidate in PLAN_CANDIDATES:
        path = PROJECT_ROOT / candidate
        if path.exists():
            plan_source = candidate
            plan_excerpt = path.read_text(errors="replace")[:4000]
            break

    return {
        "project_name": os.environ.get("NOW_WHAT_PROJECT", PROJECT_ROOT.name).title(),
        "report_timestamp": dt.datetime.now().astimezone().strftime("%b %-d, %Y · %H:%M %Z"),
        "git": {
            "branch": branch,
            "short_sha": short_sha,
            "full_sha": full_sha,
            "commits_ahead": int(ahead) if ahead.isdigit() else 0,
            "commits_behind": int(behind) if behind.isdigit() else 0,
            "is_clean": is_clean,
            "tree_state": "Clean" if is_clean else f"Dirty · {len(modified_files)} files",
            "modified_files": modified_files,
            "files_changed_count": files_changed,
            "lines_added": lines_added,
            "lines_removed": lines_removed,
            "recent_commits": recent_commits,
            "base_branch": base,
        },
        "todos": todos,
        "plan": {
            "source": plan_source,
            "excerpt": plan_excerpt,
        },
        "evidence": {
            "git": _evidence_git(is_clean, files_changed, lines_added, lines_removed, ahead, behind),
            "todo_hits": _evidence_todos(todos),
        },
    }


def _parse_shortstat(s: str) -> tuple[int, int, int]:
    if not s:
        return 0, 0, 0
    files = ins = dels = 0
    m_files = re.search(r"(\d+) files? changed", s)
    m_ins = re.search(r"(\d+) insertions?", s)
    m_del = re.search(r"(\d+) deletions?", s)
    if m_files:
        files = int(m_files.group(1))
    if m_ins:
        ins = int(m_ins.group(1))
    if m_del:
        dels = int(m_del.group(1))
    return files, ins, dels


def _scan_todos(files: list[str]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for rel in files[:50]:  # cap so we don't read the world
        path = PROJECT_ROOT / rel
        if not path.is_file():
            continue
        if path.stat().st_size > 1_000_000:
            continue
        try:
            for lineno, line in enumerate(path.read_text(errors="replace").splitlines(), start=1):
                m = TODO_PATTERN.search(line)
                if m:
                    hits.append({
                        "file": rel,
                        "line": lineno,
                        "type": m.group(1).upper(),
                        "text": (m.group(2) or "").strip()[:200],
                    })
                if len(hits) >= 30:
                    return hits
        except (OSError, UnicodeDecodeError):
            continue
    return hits


def _evidence_git(clean: bool, files: int, ins: int, dels: int, ahead: str, behind: str) -> str:
    bits = ["status", "branch", f"ahead/behind ({ahead}/{behind})", "last 5 commits"]
    if files or ins or dels:
        bits.append(f"diff --stat ({files} files / +{ins} / −{dels})")
    return ", ".join(bits)


def _evidence_todos(todos: list[dict[str, Any]]) -> str:
    if not todos:
        return "none"
    head = ", ".join(f"{t['file']}:{t['line']}" for t in todos[:3])
    return f"{len(todos)} actionable ({head}{'…' if len(todos) > 3 else ''})"


# ----------------------------------------------------------------------------
# render
# ----------------------------------------------------------------------------

PLACEHOLDER = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}", re.IGNORECASE)
SECTION_PATTERN = re.compile(
    r'\s*<tr\s+data-section="(?P<name>[a-z]+)">.*?</tr>\s*',
    re.DOTALL | re.IGNORECASE,
)


def _flatten(ctx: dict[str, Any]) -> dict[str, str]:
    """Take the synthesised report context and produce a flat {key: str} dict
    keyed by the template's placeholder names."""
    git = ctx.get("git", {}) or {}
    out: dict[str, str] = {
        "project_name": str(ctx.get("project_name", "Nirvana")),
        "report_timestamp": str(ctx.get("report_timestamp", "")),
        "git_branch": str(git.get("branch", "—")),
        "git_short_sha": str(git.get("short_sha", "—")),
        "commits_ahead": str(git.get("commits_ahead", 0)),
        "commits_behind": str(git.get("commits_behind", 0)),
        "tree_state": str(git.get("tree_state", "Clean")),
        "files_changed_count": str(git.get("files_changed_count", 0)),
        "lines_added": str(git.get("lines_added", 0)),
        "lines_removed": str(git.get("lines_removed", 0)),
    }
    tree_colors = TREE_CLEAN if git.get("is_clean") else TREE_DIRTY
    out["tree_state_bg"] = tree_colors["bg"]
    out["tree_state_fg"] = tree_colors["fg"]

    summary = ctx.get("summary", {}) or {}
    out["summary_headline"] = str(summary.get("headline", "—"))
    out["summary_current_focus"] = str(summary.get("current_focus", "—"))
    out["summary_next_action"] = str(summary.get("next_action", "—"))

    plan = ctx.get("plan_picture", {}) or {}
    out["current_phase"] = str(plan.get("current_phase", "—"))
    out["current_phase_progress"] = str(plan.get("current_phase_progress", "—"))
    out["next_phase"] = str(plan.get("next_phase", "—"))
    out["next_phase_goal"] = str(plan.get("next_phase_goal", "—"))
    out["success_criteria"] = str(plan.get("success_criteria", "—"))

    actions = list(ctx.get("actions", []))
    while len(actions) < 3:
        actions.append({})
    for i, a in enumerate(actions[:3], start=1):
        out[f"action_{i}_title"] = str(a.get("title", "—"))
        out[f"action_{i}_detail"] = str(a.get("detail", "—"))
        out[f"action_{i}_effort"] = str(a.get("effort", "—"))
        out[f"action_{i}_tag"] = str(a.get("tag", "—"))

    files = list(ctx.get("files", []))
    while len(files) < 3:
        files.append({})
    for i, f in enumerate(files[:3], start=1):
        action = str(f.get("action", "Edit"))
        colors = ACTION_CHIP_COLORS.get(action, ACTION_CHIP_COLORS["Edit"])
        out[f"file_{i}_path"] = str(f.get("path", "—"))
        out[f"file_{i}_action"] = action
        out[f"file_{i}_action_bg"] = colors["bg"]
        out[f"file_{i}_action_fg"] = colors["fg"]
        out[f"file_{i}_why"] = str(f.get("why", "—"))

    risks = list(ctx.get("risks", []))
    while len(risks) < 2:
        risks.append({})
    for i, r in enumerate(risks[:2], start=1):
        sev = str(r.get("severity", "Watch"))
        colors = SEVERITY_COLORS.get(sev, SEVERITY_COLORS["Watch"])
        out[f"risk_{i}_severity"] = sev
        out[f"risk_{i}_severity_color"] = colors["color"]
        out[f"risk_{i}_severity_bg"] = colors["bg"]
        out[f"risk_{i}_severity_fg"] = colors["fg"]
        out[f"risk_{i}_title"] = str(r.get("title", "—"))
        out[f"risk_{i}_detail"] = str(r.get("detail", "—"))

    commits = list(ctx.get("commits") or git.get("recent_commits") or [])
    while len(commits) < 5:
        commits.append({})
    for i, c in enumerate(commits[:5], start=1):
        out[f"commit_{i}_sha"] = str(c.get("sha", "—"))
        out[f"commit_{i}_message"] = str(c.get("message", "—"))

    evidence = ctx.get("evidence", {}) or {}
    out["evidence_git"] = str(evidence.get("git", "—"))
    out["evidence_plan_sources"] = str(evidence.get("plan_sources", "—"))
    out["evidence_files_skimmed"] = str(evidence.get("files_skimmed", "—"))
    out["evidence_todo_hits"] = str(evidence.get("todo_hits", "—"))
    return out


def _drop_sections(html: str, drop: set[str]) -> str:
    def replace(match: re.Match) -> str:
        return "" if match.group("name") in drop else match.group(0)
    return SECTION_PATTERN.sub(replace, html)


def render(ctx: dict[str, Any]) -> str:
    template = TEMPLATE_PATH.read_text()
    drop: set[str] = set()
    git = ctx.get("git", {}) or {}
    if git.get("is_clean") and not ctx.get("force_diff_section"):
        drop.add("diff")
    if not ctx.get("risks"):
        drop.add("risks")
    template = _drop_sections(template, drop)
    flat = _flatten(ctx)

    def sub(match: re.Match) -> str:
        key = match.group(1).lower()
        return flat.get(key, match.group(0))

    return PLACEHOLDER.sub(sub, template)


def render_and_save(ctx: dict[str, Any], out_path: Path | None = None) -> Path:
    REPORTS_DIR.mkdir(exist_ok=True)
    html = render(ctx)
    stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M")
    target = out_path or REPORTS_DIR / f"now-what-{stamp}.html"
    target.write_text(html)
    (REPORTS_DIR / "now-what-latest.html").write_text(html)
    return target


# ----------------------------------------------------------------------------
# send
# ----------------------------------------------------------------------------

def _resolve_recipient(explicit: str | None) -> str:
    if explicit:
        return explicit
    env_email = os.environ.get("NOW_WHAT_RECIPIENT") or os.environ.get("EMAIL")
    if env_email:
        return env_email
    cfg = Path.home() / ".claude" / "now-what.recipient"
    if cfg.exists():
        first = cfg.read_text().strip().splitlines()
        if first:
            return first[0].strip()
    return run(["git", "log", "-1", "--format=%ae"]) or "user@localhost"


def _build_message(html_body: str, recipient: str, subject: str, sender: str) -> str:
    headers = [
        f"From: {sender}",
        f"To: {recipient}",
        f"Subject: {subject}",
        "MIME-Version: 1.0",
        "Content-Type: text/html; charset=UTF-8",
    ]
    return "\r\n".join(headers) + "\r\n\r\n" + html_body


def send(html_path: Path, recipient: str | None, subject: str | None,
         dry_run: bool = False) -> dict[str, Any]:
    recipient = _resolve_recipient(recipient)
    branch = run(["git", "branch", "--show-current"]) or "(detached)"
    project = os.environ.get("NOW_WHAT_PROJECT", PROJECT_ROOT.name).title()
    subject = subject or f"Now What · {project} · {dt.datetime.now().strftime('%b %-d')} · {branch}"
    sender = os.environ.get("NOW_WHAT_SENDER") or f"Claude Code <claude-code@{socket.gethostname()}>"
    html_body = html_path.read_text()
    message = _build_message(html_body, recipient, subject, sender)

    result = {
        "recipient": recipient,
        "subject": subject,
        "saved": str(html_path),
        "transport": None,
        "dry_run": dry_run,
    }
    if dry_run:
        return result

    for transport in ("sendmail", "msmtp"):
        binary = _which(transport)
        if not binary:
            continue
        proc = subprocess.run(
            [binary, "-t"],
            input=message,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            result["transport"] = transport
            return result
        result["error"] = proc.stderr.strip()[:500]
    result["transport"] = None
    return result


def _which(name: str) -> str | None:
    for path in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(path) / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def _read_input(arg: str | None) -> str:
    if arg and arg != "-":
        return Path(arg).read_text()
    return sys.stdin.read()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="now-what")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("gather", help="Print raw repo context as JSON")

    p_render = sub.add_parser("render", help="Render the report HTML")
    p_render.add_argument("--input", help="Path to synthesised JSON (or - for stdin)", default="-")
    p_render.add_argument("--out", help="Override output path")

    p_send = sub.add_parser("send", help="Email the rendered report")
    p_send.add_argument("--input", help="Path to HTML to send (defaults to reports/now-what-latest.html)")
    p_send.add_argument("--email", help="Override recipient")
    p_send.add_argument("--subject", help="Override subject line")
    p_send.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "gather":
        json.dump(gather(), sys.stdout, indent=2, default=str)
        sys.stdout.write("\n")
        return 0

    if args.cmd == "render":
        try:
            ctx = json.loads(_read_input(args.input))
        except json.JSONDecodeError as e:
            print(f"error: invalid JSON ({e})", file=sys.stderr)
            return 2
        out = Path(args.out) if args.out else None
        path = render_and_save(ctx, out)
        print(path)
        return 0

    if args.cmd == "send":
        html_path = Path(args.input) if args.input else REPORTS_DIR / "now-what-latest.html"
        if not html_path.exists():
            print(f"error: {html_path} does not exist; run render first", file=sys.stderr)
            return 2
        result = send(html_path, args.email, args.subject, dry_run=args.dry_run)
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0 if result.get("transport") or result.get("dry_run") else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
