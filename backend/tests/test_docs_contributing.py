"""Guard test: docs/contributing/ must match the real Nirvana stack.

Issue #50 (epic #49): the contributing docs drifted to describe a stack we
never shipped — Postgres-only DB, Black/Prettier formatters, TypeScript,
Docker-run pytest, and OpenBB market data. The real stack is SQLite-first
dual-mode, `ruff format` + eslint `--fix`, plain JSX, venv `pytest`, and
yfinance/SEC EDGAR. This test fails until every file under docs/contributing/
is clean of those wrong-norm tokens, so the drift cannot silently return.
"""

import re
from pathlib import Path

import pytest

DOCS_DIR = Path(__file__).resolve().parents[2] / "docs" / "contributing"

# (compiled regex, human reason). Each pattern is a wrong-as-norm token that
# must not appear anywhere under docs/contributing/.
FORBIDDEN = [
    (re.compile(r"\bBlack\b"), "Black formatter — real norm is `ruff format`"),
    (re.compile(r"\bPrettier\b"), "Prettier — real norm is eslint `--fix`"),
    (re.compile(r"\bTypeScript\b"), "TypeScript — real frontend is plain JSX"),
    (
        re.compile(r"OpenBB", re.IGNORECASE),
        "OpenBB — real providers are yfinance/SEC EDGAR",
    ),
    (re.compile(r"app\.lib\.openbb"), "app.lib.openbb import does not exist"),
    (re.compile(r"postgresql://"), "Postgres test URL — tests run on SQLite"),
    (
        re.compile(r"\(PostgreSQL\)"),
        "Postgres-only DB heading — stack is SQLite-first dual-mode",
    ),
    (
        re.compile(r"docker-compose (?:exec|run) backend pytest"),
        "Docker-run pytest — real norm is venv `pytest`",
    ),
    (
        re.compile(r"localhost:8000"),
        "API base port 8000 — single-user backend runs on 6900",
    ),
]


def _doc_files():
    assert DOCS_DIR.is_dir(), f"missing docs dir: {DOCS_DIR}"
    return sorted(DOCS_DIR.glob("*.md"))


def test_contributing_docs_are_grep_clean_of_wrong_stack():
    violations = []
    for path in _doc_files():
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            for pattern, reason in FORBIDDEN:
                if pattern.search(line):
                    violations.append(
                        f"{path.name}:{lineno}: {reason} -> {line.strip()}"
                    )
    assert not violations, "Wrong-stack tokens in docs/contributing/:\n" + "\n".join(
        violations
    )


def test_engineering_principles_charter_exists():
    charter = DOCS_DIR / "engineering-principles.md"
    assert charter.is_file(), f"missing charter: {charter}"
    text = charter.read_text()
    # Each cross-cutting principle must be anchored to a path:line reference.
    assert re.search(r"\w+\.py:\d+", text), (
        "charter must anchor principles to path:line references"
    )
