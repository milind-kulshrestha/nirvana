"""run_coding_task — delegated self-extension scaffold (issue #103, epic #89 Phase 4a).

The agent's most safety-sensitive surface: delegate a repo-scoped engineering
task to a coding backend running in an **isolated git worktree**, and return a
**draft PR** for a human to review. This module is the *boundary* — deliberately
architecture-neutral:

- **Backend is injected** (``CodingBackend``). The concrete backend — Nirvana's
  own harness with a coding toolset (design note §2 Option C), or an external
  agent — is Phase 4b. Tests use a fake.
- **git/PR ops are injected** (``CodingOps``) so the whole lifecycle is testable
  without touching real git or opening a real PR.

Guardrails (design note §3): ``DESTRUCTIVE`` classification → ``Ask``; a dev-mode
gate that **hides the tool entirely** when off; worktree isolation; draft-PR-only
output that never merges and never touches the user's checked-out branch.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from app.lib.agent.result_models import CodingTaskResult
from app.lib.agent.tool_protocol import (
    Tool,
    ToolClassification,
    ToolContext,
    ToolResult,
)

logger = logging.getLogger(__name__)


@dataclass
class CodingResult:
    """What a coding backend reports after working a task in a worktree."""

    summary: str
    files_changed: list[str] = field(default_factory=list)


class CodingBackend(Protocol):
    """Performs the actual coding work inside ``workdir`` (Phase 4b concrete)."""

    async def run(self, task: str, workdir: Path) -> CodingResult: ...


class CodingOps(Protocol):
    """Injected git/PR side effects — real implementations land in Phase 4b."""

    async def create_worktree(
        self, workdir: Path, base_branch: str, branch: str
    ) -> None: ...

    async def commit_all(self, workdir: Path, message: str) -> bool:
        """Commit everything in the worktree; return whether there were changes."""

    async def open_draft_pr(self, branch: str, title: str, body: str) -> str:
        """Open a *draft* PR and return its URL."""

    async def cleanup_worktree(self, workdir: Path, branch: str) -> None: ...


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(text: str, *, max_len: int = 40) -> str:
    slug = _SLUG_RE.sub("-", text.lower()).strip("-")
    return slug[:max_len].strip("-") or "task"


_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "task": {
            "type": "string",
            "description": "The engineering task to perform in an isolated worktree.",
        },
        "base_branch": {
            "type": "string",
            "description": "Branch to base the work on (default: main).",
        },
    },
    "required": ["task"],
}


def build_run_coding_task_tool(
    *,
    enabled: bool,
    backend: CodingBackend,
    ops: CodingOps,
    coding_root: Path,
) -> Tool | None:
    """Build the ``run_coding_task`` tool, or ``None`` when the dev gate is off.

    Returning ``None`` when disabled means the tool is never registered — the
    model cannot see or invoke it in normal use.
    """
    if not enabled:
        return None

    async def handler(tool_input: dict, _ctx: ToolContext) -> ToolResult:
        task = (tool_input or {}).get("task")
        if not task or not str(task).strip():
            return ToolResult(error="run_coding_task requires a non-empty 'task'")
        base_branch = (tool_input.get("base_branch") or "main").strip() or "main"

        run_id = uuid.uuid4().hex[:8]
        branch = f"agent/{_slugify(task)}-{run_id}"
        workdir = coding_root / run_id

        try:
            await ops.create_worktree(workdir, base_branch, branch)
            result = await backend.run(task, workdir)
            had_changes = await ops.commit_all(workdir, f"agent: {task}")
            if not had_changes:
                return ToolResult(
                    output={
                        "summary": result.summary,
                        "branch": branch,
                        "pr_url": None,
                        "note": "backend produced no changes; no PR opened",
                        "files_changed": result.files_changed,
                    }
                )
            pr_url = await ops.open_draft_pr(branch, f"agent: {task}", result.summary)
            return ToolResult(
                output={
                    "summary": result.summary,
                    "branch": branch,
                    "pr_url": pr_url,
                    "files_changed": result.files_changed,
                }
            )
        except Exception as exc:  # noqa: BLE001 — surface as tool error, not a crash
            logger.warning("run_coding_task failed: %s", exc)
            return ToolResult(error=f"run_coding_task failed: {exc}")
        finally:
            try:
                await ops.cleanup_worktree(workdir, branch)
            except Exception as exc:  # noqa: BLE001 — cleanup is best-effort
                logger.warning("run_coding_task worktree cleanup failed: %s", exc)

    return Tool(
        name="run_coding_task",
        description=(
            "Delegate a repo-scoped engineering task to a coding backend in an "
            "isolated git worktree; returns a draft PR for human review. Never "
            "merges. Dev-mode gated and requires confirmation."
        ),
        input_schema=_INPUT_SCHEMA,
        result_model=CodingTaskResult,
        classification=ToolClassification.DESTRUCTIVE,
        handler=handler,
        display_name="Run coding task",
    )


def coding_tasks_enabled() -> bool:
    """Resolve the dev-mode gate: env → config.json → default False.

    Kept dependency-light and defensive so import never fails; the real wiring
    reads ``agent.coding_tasks_enabled`` via config_manager (design note §3).
    """
    try:
        from app.lib.config_manager import config_manager

        return bool(config_manager.get("agent.coding_tasks_enabled", False))
    except Exception:  # noqa: BLE001 — absent config → disabled
        return False
