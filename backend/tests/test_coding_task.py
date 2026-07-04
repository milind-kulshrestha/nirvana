"""Phase 4a — run_coding_task scaffold (issue #103).

Architecture-neutral: the coding backend and the git/PR ops are injected, so the
whole tool (dev-gate -> worktree -> delegate -> commit -> draft PR -> cleanup) is
TDD-able without a real coding agent, real git, or a real PR.
"""

from pathlib import Path

import pytest

from app.lib.agent import permissions
from app.lib.agent.coding_task import (
    CodingResult,
    build_run_coding_task_tool,
)
from app.lib.agent.tool_protocol import ToolClassification, ToolContext


class FakeBackend:
    def __init__(self, result=None, exc=None):
        self._result = result or CodingResult(
            summary="did the thing", files_changed=["a.py"]
        )
        self._exc = exc
        self.calls = []

    async def run(self, task, workdir):
        self.calls.append((task, Path(workdir)))
        if self._exc:
            raise self._exc
        return self._result


class FakeOps:
    """Records the git/PR lifecycle; commit reports whether changes existed."""

    def __init__(self, *, had_changes=True, pr_url="https://gh/pr/1"):
        self._had_changes = had_changes
        self._pr_url = pr_url
        self.created = []
        self.committed = []
        self.prs = []
        self.cleaned = []

    async def create_worktree(self, workdir, base_branch, branch):
        self.created.append((Path(workdir), base_branch, branch))

    async def commit_all(self, workdir, message):
        self.committed.append((Path(workdir), message))
        return self._had_changes

    async def open_draft_pr(self, branch, title, body):
        self.prs.append((branch, title, body))
        return self._pr_url

    async def cleanup_worktree(self, workdir, branch):
        self.cleaned.append((Path(workdir), branch))


def _build(*, enabled=True, backend=None, ops=None, root="/tmp/ct"):
    return build_run_coding_task_tool(
        enabled=enabled,
        backend=backend or FakeBackend(),
        ops=ops or FakeOps(),
        coding_root=Path(root),
    )


def _ctx():
    return ToolContext(db=None, user_id=1)


def test_disabled_gate_hides_the_tool():
    assert _build(enabled=False) is None


def test_enabled_builds_a_destructive_ask_tool():
    tool = _build(enabled=True)
    assert tool is not None
    assert tool.name == "run_coding_task"
    assert tool.classification == ToolClassification.DESTRUCTIVE
    # DESTRUCTIVE → Ask through the existing permission pipeline.
    assert type(permissions.resolve(tool, {"task": "x"})).__name__ == "Ask"


@pytest.mark.asyncio
async def test_happy_path_delegates_commits_and_opens_draft_pr():
    ops = FakeOps(pr_url="https://gh/pr/42")
    backend = FakeBackend(CodingResult(summary="added feature", files_changed=["x.py"]))
    tool = _build(backend=backend, ops=ops)

    res = await tool.handler({"task": "add a feature"}, _ctx())

    assert res.error is None
    assert res.output["pr_url"] == "https://gh/pr/42"
    assert res.output["summary"] == "added feature"
    # Lifecycle ran in order: worktree created, backend ran in it, committed, PR.
    assert ops.created and ops.prs
    assert backend.calls[0][0] == "add a feature"
    # Worktree is always cleaned up.
    assert ops.cleaned


@pytest.mark.asyncio
async def test_no_changes_skips_pr():
    ops = FakeOps(had_changes=False)
    tool = _build(ops=ops)

    res = await tool.handler({"task": "noop"}, _ctx())

    assert res.error is None
    assert res.output["pr_url"] is None
    assert ops.prs == []  # never opened a PR
    assert ops.cleaned  # still cleaned up


@pytest.mark.asyncio
async def test_backend_failure_returns_error_and_still_cleans_up():
    ops = FakeOps()
    backend = FakeBackend(exc=RuntimeError("agent crashed"))
    tool = _build(backend=backend, ops=ops)

    res = await tool.handler({"task": "boom"}, _ctx())

    assert res.is_error
    assert "agent crashed" in res.error
    assert ops.cleaned  # cleanup runs even on failure
    assert ops.prs == []


@pytest.mark.asyncio
async def test_missing_task_is_rejected():
    tool = _build()
    res = await tool.handler({}, _ctx())
    assert res.is_error


@pytest.mark.asyncio
async def test_branch_uses_agent_prefix_and_respects_base_branch():
    ops = FakeOps()
    tool = _build(ops=ops)

    await tool.handler({"task": "Fix the thing!", "base_branch": "develop"}, _ctx())

    (_workdir, base_branch, branch) = ops.created[0]
    assert base_branch == "develop"
    assert branch.startswith("agent/")
