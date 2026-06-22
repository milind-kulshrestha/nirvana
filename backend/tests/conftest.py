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
