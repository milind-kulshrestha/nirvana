"""GitCodingOps — real git-worktree + draft-PR ops for run_coding_task (#103, Phase 4b).

The concrete ``CodingOps`` (see ``coding_task.py``) that 4a injected as a fake.
Every side effect goes through one async subprocess ``runner`` seam so tests can
exercise the draft-PR path (push + ``gh``) without a real remote, while the
worktree lifecycle is exercised against a throwaway repo with the real runner.

Invariants (design note §3): work happens in an isolated worktree; the PR is
always a **draft** (never merges); the user's checked-out branch is never
touched.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Awaitable, Callable

logger = logging.getLogger(__name__)

# (cmd, cwd) -> (returncode, stdout, stderr)
Runner = Callable[[list[str], Path], Awaitable[tuple[int, str, str]]]


async def _default_runner(cmd: list[str], cwd: Path) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    return proc.returncode or 0, out.decode(), err.decode()


class GitCodingOps:
    def __init__(self, repo_root: Path, *, runner: Runner | None = None):
        self.repo_root = Path(repo_root)
        self._run = runner or _default_runner

    async def _git(
        self, args: list[str], cwd: Path | None = None
    ) -> tuple[int, str, str]:
        rc, out, err = await self._run(["git", *args], cwd or self.repo_root)
        if rc != 0:
            raise RuntimeError(f"git {' '.join(args)} failed (rc={rc}): {err.strip()}")
        return rc, out, err

    async def create_worktree(
        self, workdir: Path, base_branch: str, branch: str
    ) -> None:
        await self._git(["worktree", "add", "-b", branch, str(workdir), base_branch])

    async def commit_all(self, workdir: Path, message: str) -> bool:
        workdir = Path(workdir)
        await self._git(["add", "-A"], cwd=workdir)
        # `diff --cached --quiet` exits 0 when nothing is staged.
        rc, _, _ = await self._run(["git", "diff", "--cached", "--quiet"], workdir)
        if rc == 0:
            return False
        await self._git(["commit", "-m", message], cwd=workdir)
        return True

    async def open_draft_pr(self, branch: str, title: str, body: str) -> str:
        await self._git(["push", "-u", "origin", branch])
        rc, out, err = await self._run(
            [
                "gh",
                "pr",
                "create",
                "--draft",
                "--head",
                branch,
                "--title",
                title,
                "--body",
                body,
            ],
            self.repo_root,
        )
        if rc != 0:
            raise RuntimeError(f"gh pr create failed (rc={rc}): {err.strip()}")
        return out.strip()

    async def cleanup_worktree(self, workdir: Path, branch: str) -> None:
        # Best-effort: force-remove the worktree so a dirty tree can't wedge it.
        await self._run(
            ["git", "worktree", "remove", "--force", str(workdir)], self.repo_root
        )
