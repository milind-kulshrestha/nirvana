"""View-workflow runner — a headless agent turn driven by a view's ``workflow``
block (epic #86, issue #152).

A view (or, later, any prose/briefing target) can declare a ``workflow`` object
carrying the same persona selectors a user picks interactively — ``agent_slug``,
``skill_slugs``, ``custom_instruction_slugs``, ``model``. :func:`run_view_workflow`
rebuilds that agent by writing those selectors onto a synthetic ``Conversation``
row (which ``compose_system_prompt`` reads to assemble the prompt), then drives
one ``InvestmentAgent`` turn with ``workflow.prompt`` as the user message — the
same pattern as ``briefing/runner.py``.

The core (:func:`_run_workflow`) is target-agnostic: it takes an artifact kind +
slug + workflow dict, not a hard-coded View, so a prose target reuses it later.

Run bookkeeping (start / poll) lives in an in-memory registry keyed by ``run_id``.
``ponytail:`` in-memory + one daemon thread per run — fine for the single-process
sidecar; swap for a durable queue if runs must survive a restart.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime

from app.lib.agent.harness import InvestmentAgent
from app.lib.agent.tool_protocol import MutationTrigger

logger = logging.getLogger(__name__)

TURN_TIMEOUT_SECONDS = 600

# Same lockdown philosophy as the daily briefing: a headless Ask never blocks
# (it files a PendingAction and the turn moves on), so the workspace save op must
# be explicitly allowed or the workflow silently never persists. Deny beats
# allow. save_view/save_research folded into the workspace composite (#223).
RUN_ALLOW = ("workspace", "record_signals", "get_news_items")
RUN_DENY = (
    "execute_python",
    "run_script",
    "save_script",
    "export_report",
    "propose_action",
    "workspace:delete",
    "workspace:run",
)


class NoWorkflowError(Exception):
    """The target view has no ``workflow`` block (or does not exist)."""


class RunInProgressError(Exception):
    """A run is already in progress for this slug."""


@dataclass
class RunResult:
    run_id: str
    slug: str
    status: str  # started | completed | failed
    started_at: datetime
    completed_at: datetime | None = None
    error: str | None = None
    content: str = ""
    conversation_id: int | None = None

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "slug": self.slug,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "completed_at": (
                self.completed_at.isoformat() if self.completed_at else None
            ),
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# Harness config (mirrors briefing/runner.py)
# ---------------------------------------------------------------------------


def _merged_permissions(wf_tools: dict | None = None) -> dict:
    """Merge ``workflow.tools`` over runner defaults + user config (issue #173).

    Precedence: a workflow ``allow`` speaks with user authority — it lifts a
    runner-default deny (``RUN_DENY``) so a run can, e.g., ``run_script``. But a
    user-config deny is absolute: a workflow allow can never lift it. Deny beats
    allow downstream (``permissions.resolve``), so a tool in both lists is denied.
    """
    try:
        from app.lib.config_manager import config_manager

        user_perms = (config_manager.get_all() or {}).get("permissions", {})
    except Exception:
        user_perms = {}
    user_allow = set(user_perms.get("allow", []))
    user_deny = set(user_perms.get("deny", []))

    wf = wf_tools or {}
    wf_allow = set(wf.get("allow") or [])
    wf_deny = set(wf.get("deny") or [])

    allow = set(RUN_ALLOW) | user_allow | wf_allow
    # wf_allow lifts a runner-default deny, but user_deny stays absolute.
    deny = (set(RUN_DENY) - wf_allow) | user_deny | wf_deny
    return {"permissions": {"allow": sorted(allow), "deny": sorted(deny)}}


def _harness_config(wf_tools: dict | None = None):
    from dataclasses import replace

    from app.lib.agent.config import DEFAULT_HARNESS_CONFIG

    return replace(
        DEFAULT_HARNESS_CONFIG,
        permissions_config=_merged_permissions(wf_tools),
        max_iterations=20,
        session_memory_enabled=False,
    )


def _resolve_local_user(db):
    """Mirror routes/auth.py single-user resolution (local@nirvana.app)."""
    from app.models.user import User

    user = db.query(User).filter(User.email == "local@nirvana.app").first()
    if not user:
        user = User(email="local@nirvana.app", password_hash="single-user-mode")
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


async def _run_agent_turn(
    db,
    user_id: int,
    conversation_id: int,
    prompt: str,
    wf_tools: dict | None = None,
    trigger: MutationTrigger = MutationTrigger.WORKFLOW_RUN,
) -> dict:
    """One headless turn. Returns {'content': str, 'error': str | None}."""
    agent = InvestmentAgent(
        user_id=user_id,
        db=db,
        conversation_id=conversation_id,
        config=_harness_config(wf_tools),
        trigger=trigger,
    )
    final = {"content": "", "error": None}
    async for event in agent.stream_response([{"role": "user", "content": prompt}]):
        ev_type = event["type"]
        if ev_type == "done":
            final["content"] = event.get("content", "")
        elif ev_type == "error":
            final["error"] = event.get("message", "unknown agent error")
        elif ev_type in ("incomplete", "malformed"):
            final["error"] = (
                event.get("message")
                or f"agent turn {ev_type}: {event.get('reason', 'unknown')}"
            )
        elif ev_type == "waiting_for_action":
            final["error"] = (
                f"headless run blocked waiting for confirmation "
                f"(action_id={event.get('action_id')})"
            )
    return final


# ---------------------------------------------------------------------------
# Core run — target-agnostic
# ---------------------------------------------------------------------------


def _run_workflow(
    kind: str,
    slug: str,
    workflow: dict,
    *,
    run_id: str,
    title: str,
    db=None,
    trigger: MutationTrigger = MutationTrigger.WORKFLOW_RUN,
) -> RunResult:
    """Drive one headless agent turn from a ``workflow`` dict.

    Target-agnostic: ``kind`` is recorded but the run path is identical for a
    view or a future prose/briefing artifact.
    """
    from app.models.conversation import Conversation
    from app.models.message import Message

    owns_session = db is None
    if owns_session:
        from app.database import SessionLocal

        db = SessionLocal()

    result = RunResult(
        run_id=run_id, slug=slug, status="started", started_at=datetime.utcnow()
    )
    try:
        user = _resolve_local_user(db)

        conversation = Conversation(
            user_id=user.id,
            title=title,
            agent_slug=workflow.get("agent_slug"),
            skill_slugs=workflow.get("skill_slugs") or None,
            custom_instruction_slugs=workflow.get("custom_instruction_slugs") or None,
            model=workflow.get("model"),
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        result.conversation_id = conversation.id

        prompt = workflow["prompt"]
        db.add(Message(conversation_id=conversation.id, role="user", content=prompt))
        db.commit()

        try:
            final = asyncio.run(
                asyncio.wait_for(
                    _run_agent_turn(
                        db,
                        user.id,
                        conversation.id,
                        prompt,
                        workflow.get("tools"),
                        trigger,
                    ),
                    timeout=TURN_TIMEOUT_SECONDS,
                )
            )
        except asyncio.TimeoutError:
            final = {
                "content": "",
                "error": f"agent turn timed out after {TURN_TIMEOUT_SECONDS}s",
            }
        except Exception as e:  # timeout, crash — the run failed, not the process
            final = {"content": "", "error": f"agent turn crashed: {e}"}

        if final.get("content"):
            db.add(
                Message(
                    conversation_id=conversation.id,
                    role="assistant",
                    content=final["content"],
                )
            )
            db.commit()

        result.content = final.get("content", "")
        if final.get("error"):
            result.status = "failed"
            result.error = final["error"]
        else:
            result.status = "completed"
            if trigger == MutationTrigger.APPROVED_SCHEDULE:
                try:
                    from app.models.inbox_item import InboxItem

                    db.add(
                        InboxItem(
                            user_id=user.id,
                            kind="workflow_completed",
                            title=f"Report Ready: {title}",
                            summary=(result.content or "")[:300] or f"Scheduled run for {slug} completed.",
                            status="unread",
                            conversation_id=conversation.id,
                            view_slug=slug,
                        )
                    )
                    db.commit()
                except Exception:
                    logger.debug("views_runner: failed to record inbox item", exc_info=True)
        result.completed_at = datetime.utcnow()
        logger.info(
            "views_runner: %s/%s run %s — %s", kind, slug, run_id, result.status
        )
        return result
    finally:
        if owns_session:
            db.close()


def _substitute(prompt: str, subjects: list[str]) -> str:
    """Expand ``{{subject}}`` → first subject (or '') and ``{{subjects}}`` → a
    comma-joined list. Plain ``str.replace`` — a no-op when neither token is
    present."""
    return prompt.replace("{{subject}}", subjects[0] if subjects else "").replace(
        "{{subjects}}", ", ".join(subjects)
    )


def _stamp_last_run(slug: str, result: RunResult) -> None:
    """Persist this run's outcome on the view file so /workflows and the config
    page show a last-run that survives a sidecar restart — the in-memory ``_runs``
    registry does not. Best-effort: a stamp failure must not fail the run."""
    from app.lib.files import views as views_lib

    try:
        view = views_lib.get_view(slug)
        if view is None:
            return
        data = dict(view.raw)
        data["last_run"] = {
            "run_id": result.run_id,
            "status": result.status,
            "completed_at": (
                result.completed_at.isoformat() if result.completed_at else None
            ),
        }
        views_lib.save_view(slug, data)
    except Exception:
        logger.warning(
            "views_runner: failed to stamp last_run on %s", slug, exc_info=True
        )


def run_view_workflow(
    slug: str,
    *,
    run_id: str | None = None,
    db=None,
    trigger: MutationTrigger = MutationTrigger.WORKFLOW_RUN,
) -> RunResult:
    """Run the ``workflow`` of view ``slug``. Raises :class:`NoWorkflowError` if
    the view is missing or has no workflow. Synchronous — owns its own DB
    session unless one is injected."""
    from app.lib.files import views as views_lib

    view = views_lib.get_view(slug)
    if view is None or not view.workflow:
        raise NoWorkflowError(f"view '{slug}' has no workflow")

    workflow = {
        **view.workflow,
        "prompt": _substitute(view.workflow["prompt"], view.subjects),
    }

    result = _run_workflow(
        "views",
        slug,
        workflow,
        run_id=run_id or uuid.uuid4().hex,
        title=f"{view.title} — scheduled run",
        db=db,
        trigger=trigger,
    )
    _stamp_last_run(slug, result)
    return result


# ---------------------------------------------------------------------------
# Post-earnings summary (issue #156)
# ---------------------------------------------------------------------------


def _earnings_summary_workflow(symbol: str, event_date, view_slug: str) -> dict:
    """Synthetic workflow for one post-earnings summary run.

    Default persona (no agent_slug) with a prompt that pulls the print, checks
    primary SEC filings, searches the web for transcript/commentary/analyst
    reactions, then saves a schema-valid view so it lands in the sidebar.
    """
    return {
        "prompt": (
            f"{symbol} reported earnings today ({event_date}). Write a concise "
            f"post-earnings summary. Steps:\n"
            f"1. Fetch {symbol}'s latest earnings, quote, and fundamentals via `stocks`, "
            f"and check `filings(operation='list', symbol='{symbol}', forms=['8-K', '10-Q', '10-K'])` "
            f"for the latest primary release.\n"
            f"2. Use `web_search(category='financial report')` for the earnings call transcript, "
            f"management commentary, guidance, and analyst reactions.\n"
            f"3. Synthesize: headline beat/miss, guidance, key drivers, risks, and market reaction.\n"
            f"Finally, call `workspace(operation='save', slug='{view_slug}', view=...)` with a valid "
            f"view object: `schema_version: 1`, `title: '{symbol} Earnings — {event_date}'`, "
            f"`subjects: ['{symbol}']`, and `blocks` where EVERY block uses `kind` (never `type`) "
            f"from ONLY: `markdown` (`{{kind: 'markdown', content: '...'}}`), `metric_grid` "
            f"(`{{kind: 'metric_grid', items: [{{label, value, trend?}}]}}`), or `table` "
            f"(`{{kind: 'table', columns: [...], rows: [...]}}`)."
        ),
    }


def run_earnings_summary(
    symbol: str,
    event_date,
    *,
    db=None,
    trigger: MutationTrigger = MutationTrigger.WORKFLOW_RUN,
) -> RunResult:
    """Run a headless post-earnings summary for ``symbol`` and save it as a view
    ``earnings-{SYMBOL}-{YYYY-MM-DD}``. Synchronous — owns its own DB session
    unless one is injected."""
    symbol = symbol.upper()
    view_slug = f"earnings-{symbol}-{event_date}"
    return _run_workflow(
        "earnings",
        view_slug,
        _earnings_summary_workflow(symbol, event_date, view_slug),
        run_id=uuid.uuid4().hex,
        title=f"{symbol} Earnings — {event_date}",
        db=db,
        trigger=trigger,
    )


# ---------------------------------------------------------------------------
# Run registry (async start + poll for the /run endpoints)
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_runs: dict[str, RunResult] = {}


def get_run(run_id: str) -> RunResult | None:
    with _lock:
        return _runs.get(run_id)


def _active_run_for(slug: str) -> RunResult | None:
    return next(
        (r for r in _runs.values() if r.slug == slug and r.status == "started"), None
    )


def start_view_run(slug: str) -> RunResult:
    """Register + launch a background run for view ``slug``; return it immediately
    with ``status="started"``. Raises :class:`NoWorkflowError` (→404) if the view
    has no workflow, :class:`RunInProgressError` (→409) if one is already running."""
    from app.lib.files import views as views_lib

    view = views_lib.get_view(slug)
    if view is None or not view.workflow:
        raise NoWorkflowError(f"view '{slug}' has no workflow")

    run_id = uuid.uuid4().hex
    with _lock:
        if _active_run_for(slug) is not None:
            raise RunInProgressError(f"a run is already in progress for '{slug}'")
        run = RunResult(
            run_id=run_id, slug=slug, status="started", started_at=datetime.utcnow()
        )
        _runs[run_id] = run

    threading.Thread(target=_execute_run, args=(run,), daemon=True).start()
    return run


def _execute_run(run: RunResult) -> None:
    """Background thread body: run the workflow and copy the outcome onto the
    registered run record so pollers see the transition."""
    try:
        outcome = run_view_workflow(run.slug, run_id=run.run_id)
        status, error, completed = outcome.status, outcome.error, outcome.completed_at
        conversation_id = outcome.conversation_id
    except Exception as e:
        logger.exception("views_runner: run %s crashed", run.run_id)
        status, error, completed, conversation_id = (
            "failed",
            str(e),
            datetime.utcnow(),
            None,
        )
    with _lock:
        run.status = status
        run.error = error
        run.completed_at = completed
        run.conversation_id = conversation_id
