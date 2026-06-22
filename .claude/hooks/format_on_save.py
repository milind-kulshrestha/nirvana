#!/usr/bin/env python3
"""
PostToolUse formatter. After Claude edits/writes a file, auto-format it.

- Python (.py)        -> ruff format ONLY   (ruff must be on PATH)
- JS/TS (.js/.jsx/    -> nearest node_modules/.bin/eslint --fix
   .ts/.tsx/.mjs/.cjs)

Deliberately formatting-only for Python: we do NOT run `ruff check --fix`
because its autofixes (F401 unused-import removal, F541 f-string-prefix
stripping) delete imports/prefixes that are only momentarily unused mid-edit —
e.g. an import added one edit before the code that uses it. Linting belongs in
the test/CI step, not in a save hook that fights in-progress code. See the
"Editing / formatting gotchas" note in CLAUDE.md.

Best-effort only: unknown extensions, missing tools, or any error are silently
skipped. This hook never blocks the workflow (always exits 0).
"""

import json
import os
import shutil
import subprocess
import sys

JS_EXTS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}


def find_local_eslint(start_dir):
    """Walk up from start_dir looking for node_modules/.bin/eslint."""
    cur = os.path.abspath(start_dir)
    while True:
        candidate = os.path.join(cur, "node_modules", ".bin", "eslint")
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
        return 0

    tool_input = data.get("tool_input", {}) or {}
    tool_response = data.get("tool_response", {}) or {}
    file_path = (
        tool_input.get("file_path")
        or tool_response.get("filePath")
        or tool_input.get("notebook_path")
        or ""
    )
    if not file_path or not os.path.isfile(file_path):
        return 0

    _, ext = os.path.splitext(file_path)
    ext = ext.lower()

    try:
        if ext == ".py":
            ruff = shutil.which("ruff")
            if ruff:
                # Format only. No `ruff check --fix` — see module docstring.
                subprocess.run(
                    [ruff, "format", file_path], capture_output=True, timeout=30
                )
        elif ext in JS_EXTS:
            eslint = find_local_eslint(os.path.dirname(file_path))
            if eslint:
                subprocess.run(
                    [eslint, "--fix", file_path],
                    capture_output=True,
                    timeout=60,
                    cwd=os.path.dirname(eslint),
                )
    except Exception:
        pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
