#!/usr/bin/env python3
"""
PreToolUse guard. Blocks writing real-looking API keys / private keys into
files, so secrets never land in tracked source.

Scans the *new* content of Write/Edit/MultiEdit/NotebookEdit calls for known
provider key shapes. Placeholders like "sk-ant-..." or "tvly-..." don't match
(the patterns require a run of real key characters).

Exits 2 (blocks) when a secret is found; otherwise exits 0.

Allowlist: the local secret store (~/.nirvana/config.json) and anything under
~/.claude/ are permitted — those are the legitimate homes for keys.
"""
import json
import os
import re
import sys

# (label, compiled pattern) — each requires enough real chars to skip placeholders.
PATTERNS = [
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_-]{24,}")),
    ("OpenAI API key", re.compile(r"sk-(?:proj-)?[A-Za-z0-9]{24,}")),
    ("Groq API key", re.compile(r"gsk_[A-Za-z0-9]{24,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("Tavily API key", re.compile(r"tvly-[A-Za-z0-9]{16,}")),
    ("AWS access key id", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]


def collect_new_content(tool_name, tool_input):
    """Return the text this tool call would introduce into a file."""
    parts = []
    if tool_name == "Write":
        parts.append(tool_input.get("content", ""))
    elif tool_name == "Edit":
        parts.append(tool_input.get("new_string", ""))
    elif tool_name == "MultiEdit":
        for e in tool_input.get("edits", []) or []:
            parts.append(e.get("new_string", ""))
    elif tool_name == "NotebookEdit":
        parts.append(tool_input.get("new_source", ""))
    return "\n".join(p for p in parts if p)


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    tool_name = data.get("tool_name", "")
    tool_input = data.get("tool_input", {}) or {}
    file_path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""

    # Allowlist: legitimate secret homes.
    norm = os.path.abspath(os.path.expanduser(file_path)) if file_path else ""
    nirvana_cfg = os.path.expanduser("~/.nirvana/config.json")
    claude_dir = os.path.expanduser("~/.claude") + os.sep
    if norm == os.path.abspath(nirvana_cfg) or (norm and norm.startswith(claude_dir)):
        sys.exit(0)

    content = collect_new_content(tool_name, tool_input)
    if not content:
        sys.exit(0)

    for label, pat in PATTERNS:
        m = pat.search(content)
        if m:
            snippet = m.group(0)
            masked = snippet[:8] + "…" + snippet[-3:] if len(snippet) > 14 else snippet[:4] + "…"
            print(f"BLOCKED: this write contains what looks like a real {label} "
                  f"({masked}).", file=sys.stderr)
            print("Secrets must not be written into source files. Put the key in "
                  "~/.nirvana/config.json or an env var and read it from there.",
                  file=sys.stderr)
            sys.exit(2)

    sys.exit(0)


if __name__ == "__main__":
    main()
