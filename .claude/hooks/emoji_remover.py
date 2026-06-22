#!/usr/bin/env python3
"""
Emoji guard hook for Claude Code (PostToolUse: Edit/MultiEdit/Write/NotebookEdit).

Blocks emojis that an edit *introduces*, while leaving pre-existing emoji alone:

- Edit / MultiEdit: compares new_string against old_string and blocks only when a
  NET-NEW emoji appears (one not already present in the replaced text). This means
  carrying an existing emoji through an unrelated edit — e.g. touching a doc line
  that already contains a status marker — no longer blocks. Only emoji you are
  actually adding are caught.
- Write / NotebookEdit: full-content/new-source replacement, so the author owns
  all of it — scan the whole new content.

Exits 2 to block when net-new emoji is found, else 0. Never blocks on read/parse
errors (best-effort guard).
"""

import json
import sys
import re

EMOJI_PATTERN = re.compile(
    "["
    "\U0001f600-\U0001f64f"  # emoticons
    "\U0001f300-\U0001f5ff"  # symbols & pictographs
    "\U0001f680-\U0001f6ff"  # transport & map symbols
    "\U0001f1e0-\U0001f1ff"  # flags
    "\U00002700-\U000027bf"  # dingbats
    "\U0001f900-\U0001f9ff"  # supplemental symbols
    "\U00002600-\U000026ff"  # misc symbols
    "\U0001fa70-\U0001faff"  # symbols and pictographs extended-A
    "\U00002300-\U000023ff"  # misc technical
    "]+",
    flags=re.UNICODE,
)


def emoji_chars(text):
    """Set of distinct emoji characters present in text."""
    found = set()
    for run in EMOJI_PATTERN.findall(text or ""):
        found.update(run)
    return found


def net_new_emoji(tool_name, tool_input):
    """Return True if this edit introduces an emoji not already in the old text."""
    if tool_name == "Edit":
        added = emoji_chars(tool_input.get("new_string", "")) - emoji_chars(
            tool_input.get("old_string", "")
        )
        return bool(added)
    if tool_name == "MultiEdit":
        for e in tool_input.get("edits", []) or []:
            if emoji_chars(e.get("new_string", "")) - emoji_chars(
                e.get("old_string", "")
            ):
                return True
        return False
    if tool_name == "Write":
        return bool(emoji_chars(tool_input.get("content", "")))
    if tool_name == "NotebookEdit":
        return bool(emoji_chars(tool_input.get("new_source", "")))
    return False


try:
    input_data = json.load(sys.stdin)
    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {}) or {}

    if net_new_emoji(tool_name, tool_input):
        file_path = (
            tool_input.get("file_path")
            or tool_input.get("notebook_path")
            or "this file"
        )
        print(
            f"This edit adds a NEW emoji to {file_path}. Emojis are not allowed in "
            "source — replace it with a text equivalent like [X], [OK], [WARNING]. "
            "(Pre-existing emoji you only carried through are fine.)",
            file=sys.stderr,
        )
        sys.exit(2)

    sys.exit(0)

except Exception:
    sys.exit(0)
