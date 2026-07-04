"""Phase 4b (part 1) — GitCodingOps: real git worktree + draft-PR ops (#103).

Worktree lifecycle runs against a real throwaway git repo. The draft-PR path
(push + gh) is exercised through an injected subprocess runner so no real push
or GitHub call happens in tests.
"""

import subprocess
from pathlib import Path

import pytest

from app.lib.agent.git_coding_ops import GitCodingOps


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.email", "t@t.dev")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "init")
    return root


@pytest.mark.asyncio
async def test_create_worktree_checks_out_branch_from_base(repo, tmp_path):
    ops = GitCodingOps(repo)
    wt = tmp_path / "wt"
    await ops.create_worktree(wt, "main", "agent/x")
    assert wt.is_dir()
    head = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=wt,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert head == "agent/x"


@pytest.mark.asyncio
async def test_commit_all_reports_changes_and_no_changes(repo, tmp_path):
    ops = GitCodingOps(repo)
    wt = tmp_path / "wt"
    await ops.create_worktree(wt, "main", "agent/y")

    # No edits yet → nothing to commit.
    assert await ops.commit_all(wt, "empty") is False

    (wt / "new.py").write_text("print(1)\n")
    assert await ops.commit_all(wt, "add new.py") is True

    log = subprocess.run(
        ["git", "log", "--oneline"], cwd=wt, check=True, capture_output=True, text=True
    ).stdout
    assert "add new.py" in log


@pytest.mark.asyncio
async def test_cleanup_removes_worktree(repo, tmp_path):
    ops = GitCodingOps(repo)
    wt = tmp_path / "wt"
    await ops.create_worktree(wt, "main", "agent/z")
    assert wt.is_dir()
    await ops.cleanup_worktree(wt, "agent/z")
    assert not wt.exists()


@pytest.mark.asyncio
async def test_open_draft_pr_pushes_and_calls_gh_draft(repo):
    calls = []

    async def fake_runner(cmd, cwd):
        calls.append(cmd)
        if cmd[:2] == ["gh", "pr"]:
            return (0, "https://github.com/o/r/pull/7\n", "")
        return (0, "", "")

    ops = GitCodingOps(repo, runner=fake_runner)
    url = await ops.open_draft_pr("agent/z", "agent: do x", "summary body")

    assert url == "https://github.com/o/r/pull/7"
    # Pushed the branch, then created a *draft* PR.
    assert ["git", "push", "-u", "origin", "agent/z"] in calls
    gh = next(c for c in calls if c[:2] == ["gh", "pr"])
    assert "--draft" in gh and "agent/z" in gh
