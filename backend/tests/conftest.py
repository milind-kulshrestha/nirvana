"""Shared pytest fixtures.

Keeps the test suite from polluting the user's real ``~/.nirvana/logs`` when a
test drives the agent harness (issue #47). The harness creates a ``TurnLogger``
internally with no injectable dir, so we redirect the default via the
``NIRVANA_LOGS_DIR`` env var for every test.
"""

import tempfile

import pytest


@pytest.fixture(autouse=True)
def isolate_turn_logs(monkeypatch):
    """Point TurnLogger's default log dir at a throwaway temp dir for each test."""
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("NIRVANA_LOGS_DIR", tmp)
        yield tmp


@pytest.fixture(autouse=True)
def isolate_result_store(monkeypatch):
    """Point the tool-result store (#328) at a throwaway temp dir for each test."""
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("NIRVANA_RESULTS_DIR", tmp)
        yield tmp


@pytest.fixture(autouse=True)
def isolate_scratchpad(monkeypatch, tmp_path):
    """Keep harness tests out of the user's real ~/.nirvana/scratchpad.

    Scratchpad resolves ``_NIRVANA_DIR / "scratchpad"`` per call; without this,
    tests using conversation ids like 1/42/55 appended to real conversations'
    working memory.
    """
    from app.lib.agent import scratchpad

    monkeypatch.setattr(scratchpad, "_NIRVANA_DIR", tmp_path / "nirvana")
