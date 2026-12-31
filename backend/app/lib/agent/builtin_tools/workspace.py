"""Calendar, alerts, workspace files/views/scripts, web search/fetch, and skills tools."""

import asyncio
import ipaddress
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from app.config import settings
from app.lib.agent.builtin_tools.common import (
    _HEARTBEAT_PATH,
    _NIRVANA_DIR,
    _normalize_batch_ids,
    _run_batch,
)
from app.lib.agent.state_patch import PatchOp, StatePatch
from app.lib.agent.tool_protocol import ToolContext, ToolResult
from app.models.watchlist import Watchlist
from app.models.watchlist_item import WatchlistItem

logger = logging.getLogger(__name__)

async def handle_calendar(input: dict, ctx: ToolContext) -> ToolResult:
    """Query upcoming/recent calendar events (earnings, dividends, macro)."""
    from datetime import date, timedelta

    from app.models.calendar_event import CalendarEvent
    from app.models.portfolio_position import PortfolioPosition

    days_ahead = max(0, min(int(input.get("days_ahead", 14)), 90))
    days_back = max(0, min(int(input.get("days_back", 0)), 30))
    today = date.today()
    start_date = today - timedelta(days=days_back)
    end_date = today + timedelta(days=days_ahead)

    q = ctx.db.query(CalendarEvent).filter(
        CalendarEvent.event_date >= start_date,
        CalendarEvent.event_date <= end_date,
    )
    if input.get("event_type"):
        q = q.filter(CalendarEvent.event_type == input["event_type"])
    if input.get("symbol"):
        q = q.filter(CalendarEvent.ticker == input["symbol"].upper())

    rows = q.order_by(CalendarEvent.event_date.asc(), CalendarEvent.id.asc()).all()

    if input.get("holdings_only"):
        wl_syms = {
            r[0].upper()
            for r in ctx.db.query(WatchlistItem.symbol)
            .join(Watchlist, WatchlistItem.watchlist_id == Watchlist.id)
            .filter(Watchlist.user_id == ctx.user_id)
            .distinct()
            .all()
            if r[0]
        }
        try:
            pf_syms = {
                r[0].upper()
                for r in ctx.db.query(PortfolioPosition.symbol).distinct().all()
                if r[0] and "*" not in r[0] and " " not in r[0]
            }
        except Exception:
            pf_syms = set()
        universe = wl_syms | pf_syms
        rows = [r for r in rows if r.ticker is None or r.ticker.upper() in universe]

    events = [
        {
            "id": r.id,
            "event_date": r.event_date.isoformat(),
            "event_type": r.event_type,
            "title": r.title,
            "ticker": r.ticker,
            "importance": r.importance,
            "source": r.source,
            "details": r.meta_json,
        }
        for r in rows[:100]
    ]
    return ToolResult(
        output={
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "count": len(events),
            "events": events,
        }
    )


def _serialize_alert_for_tool(alert) -> dict:
    return {
        "id": alert.id,
        "symbol": alert.symbol,
        "condition_type": alert.condition_type,
        "params": alert.params or {},
        "repeat": bool(alert.repeat),
        "status": alert.status,
        "message": alert.message,
        "on_trigger": alert.on_trigger or "notify",
        "on_trigger_prompt": alert.on_trigger_prompt,
        "on_trigger_view_slug": alert.on_trigger_view_slug,
        "last_triggered_at": (
            alert.last_triggered_at.isoformat() if alert.last_triggered_at else None
        ),
        "created_at": alert.created_at.isoformat() if alert.created_at else None,
    }


async def handle_alerts_list(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import list_alerts

    rows = list_alerts(ctx.db, user_id=ctx.user_id)
    if input.get("symbol"):
        sym = input["symbol"].upper()
        rows = [r for r in rows if r.symbol.upper() == sym]
    if input.get("status"):
        rows = [r for r in rows if r.status == input["status"]]
    return ToolResult(
        output={
            "count": len(rows),
            "alerts": [_serialize_alert_for_tool(r) for r in rows],
        }
    )


async def handle_alerts_create(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.registry import UnknownConditionError
    from app.lib.alerts.service import create_alert

    params = dict(input.get("params") or {})
    if "threshold" in input and "threshold" not in params:
        params["threshold"] = input["threshold"]
    try:
        alert = create_alert(
            ctx.db,
            user_id=ctx.user_id,
            symbol=input["symbol"],
            condition_type=input["condition_type"],
            params=params,
            repeat=bool(input.get("repeat", False)),
            message=input.get("message"),
            on_trigger=input.get("on_trigger", "notify"),
            on_trigger_prompt=input.get("on_trigger_prompt"),
            on_trigger_view_slug=input.get("on_trigger_view_slug"),
        )
    except (UnknownConditionError, ValueError) as exc:
        return ToolResult(error=str(exc))
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_update(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.registry import UnknownConditionError
    from app.lib.alerts.service import AlertNotFoundError, update_alert

    kwargs: dict = {}
    if "params" in input:
        kwargs["params"] = input["params"]
    elif "threshold" in input:
        kwargs["params"] = {"threshold": input["threshold"]}
    if "message" in input:
        kwargs["message"] = input["message"]
    if "repeat" in input:
        kwargs["repeat"] = input["repeat"]
    if "on_trigger" in input:
        kwargs["on_trigger"] = input["on_trigger"]
    if "on_trigger_prompt" in input:
        kwargs["on_trigger_prompt"] = input["on_trigger_prompt"]
    if "on_trigger_view_slug" in input:
        kwargs["on_trigger_view_slug"] = input["on_trigger_view_slug"]
    try:
        alert = update_alert(
            ctx.db, user_id=ctx.user_id, alert_id=int(input["alert_id"]), **kwargs
        )
    except (AlertNotFoundError, UnknownConditionError, ValueError) as exc:
        return ToolResult(error=str(exc))
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_rearm(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import AlertNotFoundError, update_alert

    try:
        alert = update_alert(
            ctx.db, user_id=ctx.user_id, alert_id=int(input["alert_id"]), rearm=True
        )
    except AlertNotFoundError:
        return ToolResult(error=f"Alert {input['alert_id']} not found")
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_disable(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import AlertNotFoundError, update_alert

    try:
        alert = update_alert(
            ctx.db, user_id=ctx.user_id, alert_id=int(input["alert_id"]), disable=True
        )
    except AlertNotFoundError:
        return ToolResult(error=f"Alert {input['alert_id']} not found")
    return ToolResult(output=_serialize_alert_for_tool(alert))


async def handle_alerts_delete(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.alerts.service import AlertNotFoundError, delete_alert

    alert_id = int(input["alert_id"])
    try:
        delete_alert(ctx.db, user_id=ctx.user_id, alert_id=alert_id)
    except AlertNotFoundError:
        return ToolResult(error=f"Alert {alert_id} not found")
    return ToolResult(output={"alert_id": alert_id, "status": "deleted"})


async def handle_workspace_delete(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.files import views as views_lib
    from app.lib.files.base import SlugError

    slug = (input.get("slug") or "").strip()
    if not slug:
        return ToolResult(error="workspace delete requires 'slug'")
    try:
        deleted = views_lib.delete_view(slug)
    except SlugError as exc:
        return ToolResult(error=str(exc))
    if not deleted:
        return ToolResult(error=f"View '{slug}' not found")
    return ToolResult(output={"slug": slug, "status": "deleted"})


async def handle_workspace_run(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib import views_runner

    slug = (input.get("slug") or "").strip()
    if not slug:
        return ToolResult(error="workspace run requires 'slug'")
    try:
        run = views_runner.start_view_run(slug)
    except (views_runner.NoWorkflowError, views_runner.RunInProgressError) as exc:
        return ToolResult(error=str(exc))
    return ToolResult(
        output={"slug": slug, "run_id": run.run_id, "status": run.status}
    )


async def handle_delete_script(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.agent import scripts as scripts_mod

    slug = (input.get("slug") or "").strip()
    if not slug:
        return ToolResult(error="delete_script requires 'slug'")
    try:
        deleted = scripts_mod.delete_script(slug)
    except ValueError as exc:
        return ToolResult(error=str(exc))
    if not deleted:
        return ToolResult(error=f"Script '{slug}' not found")
    return ToolResult(output={"slug": slug, "status": "deleted"})


async def handle_list_scheduled_jobs(input: dict, ctx: ToolContext) -> ToolResult:
    from app.lib.scheduler import scheduler
    from app.routes.scheduler import _classify

    jobs = []
    for job in scheduler.get_jobs():
        nrt = getattr(job, "next_run_time", None)
        jobs.append(
            {
                "id": job.id,
                "name": job.name or job.id,
                "type": _classify(job.id),
                "next_run_time": nrt.isoformat() if nrt else None,
                "trigger": str(job.trigger),
            }
        )
    jobs.sort(key=lambda j: (j["type"] != "agentic", j["next_run_time"] or ""))
    return ToolResult(output={"count": len(jobs), "jobs": jobs})

async def handle_create_monitor(input: dict, ctx: ToolContext) -> ToolResult:
    """Create a background price monitor by persisting an armed Alert row.

    Backed by the alerts harness (#76): the row is evaluated each scheduler tick
    via the evaluator registry. Replaces the former monitors.json sidecar so a
    created monitor actually fires.
    """
    try:
        from app.lib.alerts.service import create_alert, normalize_alert_payload

        symbol = input["symbol"].upper()
        condition = input["condition"]
        threshold = input["threshold"]
        message = input.get("message", f"{symbol} is {condition} {threshold}")

        fields = normalize_alert_payload(
            {
                "symbol": symbol,
                "condition": condition,
                "threshold": threshold,
                "message": message,
                "repeat": input.get("repeat", False),
            }
        )
        alert = create_alert(ctx.db, user_id=ctx.user_id, **fields)

        return ToolResult(
            output={
                "alert_id": alert.id,
                "symbol": alert.symbol,
                "condition": condition,
                "threshold": threshold,
                "message": alert.message,
                "status": alert.status,
            }
        )
    except Exception as e:
        return ToolResult(error=str(e))


async def handle_export_report(input: dict, ctx: ToolContext) -> ToolResult:
    """Export a markdown analysis report to disk."""
    try:
        title = input["title"]
        content = input["content"]
        filename = input.get("filename")

        if not filename:
            safe_title = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{safe_title}_{timestamp}.md"

        # Ensure filename is safe (no path traversal)
        filename = Path(filename).name

        exports_dir = _NIRVANA_DIR / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)

        file_path = exports_dir / filename
        report_content = f"# {title}\n\n*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n\n{content}"
        file_path.write_text(report_content)

        return ToolResult(
            output={
                "filename": filename,
                "path": str(file_path),
                "size_bytes": file_path.stat().st_size,
                "status": "exported",
            }
        )
    except Exception as e:
        return ToolResult(error=str(e))

async def handle_heartbeat(input: dict, ctx: ToolContext) -> ToolResult:
    """View or update the heartbeat monitoring checklist."""
    action = input["action"]
    try:
        if action == "view":
            if not _HEARTBEAT_PATH.exists():
                return ToolResult(
                    output="No heartbeat configured yet. Use 'update' action to create one."
                )
            return ToolResult(output=_HEARTBEAT_PATH.read_text())
        elif action == "update":
            content = input.get("content", "")
            _NIRVANA_DIR.mkdir(parents=True, exist_ok=True)
            _HEARTBEAT_PATH.write_text(content)
            return ToolResult(
                output=f"Heartbeat checklist updated ({len(content)} chars)."
            )
        return ToolResult(error=f"Unknown heartbeat action: {action}")
    except Exception as e:
        return ToolResult(error=str(e))

async def handle_skill(input: dict, ctx: ToolContext) -> ToolResult:
    """Load `~/.nirvana/skills/<slug>/SKILL.md` and return the body verbatim.

    The body IS the prompt — there is no execution sandbox. The agent reads
    it and follows the instructions using existing tools.
    """
    from app.lib.files import skills as skills_files
    from app.lib.files.base import SlugError

    slug = input.get("skill", "")
    if not slug:
        return ToolResult(error="Skill slug is required.")
    if (
        ctx.allowed_skill_slugs is not None
        and slug not in ctx.allowed_skill_slugs
    ):
        return ToolResult(error=f"Skill '{slug}' is not enabled for this conversation.")
    try:
        skill = skills_files.get_skill(slug)
    except SlugError as exc:
        return ToolResult(error=f"Invalid skill slug '{slug}': {exc}")
    if skill is None:
        return ToolResult(error=f"Skill '{slug}' not found.")
    from app.lib.agent.skill_manage import record_skill_usage

    record_skill_usage(slug)
    return ToolResult(output=skill.body)


async def handle_web_search(input: dict, ctx: ToolContext) -> ToolResult:
    """Search the web using Exa API with highlights for token efficiency."""
    from app.config import settings
    from app.lib.files.config_files import is_data_source_enabled

    if not is_data_source_enabled("exa"):
        return ToolResult(error="Exa web search is disabled in financial-data.json.")

    api_key = settings.EXA_API_KEY
    if not api_key:
        return ToolResult(
            error="EXA_API_KEY not configured. Set it in ~/.nirvana/config.json or as an environment variable."
        )

    query = input.get("query", "").strip()
    if not query:
        return ToolResult(error="Query is required.")

    num_results = min(max(input.get("num_results", 5), 1), 10)
    category = input.get("category")
    include_domains = input.get("include_domains")

    try:
        from exa_py import Exa

        exa = Exa(api_key=api_key)

        kwargs = {
            "query": query,
            "num_results": num_results,
            "type": "auto",
            "contents": {"highlights": True},
        }
        if category:
            kwargs["category"] = category
        if include_domains:
            kwargs["include_domains"] = include_domains

        result = await asyncio.to_thread(exa.search, **kwargs)

        results = []
        for r in result.results:
            item = {
                "title": r.title,
                "url": r.url,
                "published_date": r.published_date,
            }
            if hasattr(r, "highlights") and r.highlights:
                item["highlights"] = r.highlights
            results.append(item)

        return ToolResult(
            output={
                "query": query,
                "num_results": len(results),
                "results": results,
            }
        )
    except ImportError:
        return ToolResult(error="exa-py package not installed. Run: pip install exa-py")
    except Exception as e:
        logger.error(f"Exa search failed: {e}")
        return ToolResult(error=f"Web search failed: {e}")


def _validate_public_url(url: str) -> str | None:
    """Return an error string if *url* is not a safe public http(s) URL."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return "web_fetch only supports http:// and https:// URLs."
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return "web_fetch cannot fetch localhost or local network addresses."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return "web_fetch cannot fetch private or loopback IP addresses."
    except ValueError:
        pass
    return None


async def handle_web_fetch(input: dict, ctx: ToolContext) -> ToolResult:
    """Fetch clean full text from a public web URL (Exa contents -> HTTP fallback)."""
    import httpx

    from app.lib.providers.sec_edgar import _html_to_text

    url = str(input.get("url") or "").strip()
    if not url:
        return ToolResult(error="web_fetch requires a 'url'.")
    err = _validate_public_url(url)
    if err:
        return ToolResult(error=err)

    max_chars = max(1000, min(int(input.get("max_chars") or 30_000), 60_000))

    # Prefer Exa get_contents when configured (clean extraction on JS/IR sites).
    api_key = settings.EXA_API_KEY
    if api_key:
        try:
            from exa_py import Exa

            exa = Exa(api_key=api_key)
            resp = await asyncio.to_thread(exa.get_contents, [url], text=True)
            results = getattr(resp, "results", None) or []
            if results and getattr(results[0], "text", None):
                text = results[0].text.strip()
                return ToolResult(
                    output={
                        "url": url,
                        "title": getattr(results[0], "title", None) or "",
                        "source": "exa",
                        "total_chars": len(text),
                        "truncated": len(text) > max_chars,
                        "text": text[:max_chars],
                    }
                )
        except Exception as exc:
            logger.debug("Exa get_contents fallback to HTTP for %s: %s", url, exc)

    try:
        r = await asyncio.to_thread(
            httpx.get,
            url,
            headers={"User-Agent": "Nirvana/1.0 (investment research reader)"},
            timeout=15.0,
            follow_redirects=True,
        )
        r.raise_for_status()
        raw = r.text
        title_match = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw)
        title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else ""
        cleaned = _html_to_text(raw) if "<" in raw and ">" in raw else raw.strip()
        return ToolResult(
            output={
                "url": url,
                "title": title,
                "source": "http",
                "total_chars": len(cleaned),
                "truncated": len(cleaned) > max_chars,
                "text": cleaned[:max_chars],
            }
        )
    except Exception as exc:
        return ToolResult(error=f"web_fetch failed for {url}: {exc}")


# ---------------------------------------------------------------------------
# Artifact tools: research docs + composed views (user-space files)
# ---------------------------------------------------------------------------


async def handle_search_views(input: dict, ctx: ToolContext) -> ToolResult:
    """Search notes by ``query`` (substring over title/subjects/tags) plus
    optional ``subjects``/``tags`` membership filters (#222/#223).

    Delegates to ``views.search_views``, which scans the unified note store —
    including legacy ``research/*.md`` folded in by dual-read — so this one op
    covers the old ``get_research``/``get_view`` list surfaces. Returns
    ``summary()`` dicts (no blocks)."""
    from app.lib.files import views as views_lib

    notes = views_lib.search_views(
        str(input.get("query") or ""),
        subjects=input.get("subjects") or None,
        tags=input.get("tags") or None,
    )
    return ToolResult(output={"notes": notes})


async def _save_research_as_view(input: dict, ctx: ToolContext) -> ToolResult:
    """Compose a research note (flat symbol/body/... params) onto the unified
    view schema and persist it as ``views/<slug>.json`` (#223).

    One note kind (D1): a research save is a view save composed via
    ``research_to_view`` — the same function dual-read uses (#222) — so a saved
    note is 1:1 with how a legacy ``.md`` would surface. No new ``.md`` is ever
    written; a same-slug legacy ``.md`` is superseded by ``save_view``.
    execute_python artifacts named in ``artifacts`` are pinned into the durable
    research asset store (issue #92) and carried into the view's manifest, served
    by slug at ``/api/artifacts/research/<slug>/<name>`` (unchanged route)."""
    from app.lib.files import research as research_lib
    from app.lib.files import views as views_lib
    from app.lib.files.base import FrontmatterError, SlugError

    try:
        symbol = str(input["symbol"]).strip().upper()
        slug = research_lib.symbol_to_slug(symbol)

        # Pin execute_python artifacts into durable research storage, recording
        # the surviving manifest (issue #92) — the one capability a plain compose
        # would drop. attach_assets writes under research/_assets/<slug>/, which
        # _supersede_legacy_note leaves intact and the artifact route resolves.
        artifacts: list[dict] = []
        names = input.get("artifacts") or []
        if names:
            from app.lib.agent.code_execution import (
                _render_hint_for,
                resolve_exec_artifact,
            )

            conv = getattr(ctx, "conversation_id", None)
            conv = str(conv) if conv is not None else "adhoc"
            sources = []
            for name in names:
                try:
                    src = resolve_exec_artifact(conv, str(name))
                except ValueError:
                    continue  # traversal attempt — skip
                if src is not None:
                    sources.append((src.name, src, _render_hint_for(src.name)))
            artifacts = research_lib.attach_assets(slug, sources)

        # research_to_view reads slug/symbol/name/conviction/tags/metrics/body/
        # artifacts only; last_updated/path/raw_frontmatter are placeholders.
        research = research_lib.Research(
            slug=slug,
            symbol=symbol,
            name=input.get("name"),
            conviction=input.get("conviction"),
            last_updated=None,
            tags=input.get("tags") or [],
            metrics=input.get("metrics") or [],
            body=input.get("body") or "",
            path=Path(f"{slug}.md"),
            raw_frontmatter={},
            artifacts=artifacts,
        )
        doc = views_lib.save_view(slug, views_lib.research_to_view(research))
        return ToolResult(
            output={
                "slug": doc.slug,
                "title": doc.title,
                "url": f"/views/{doc.slug}",
                "status": "saved",
            }
        )
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except (FrontmatterError, SlugError) as e:
        return ToolResult(error=str(e))
    except Exception as e:
        logger.error(f"workspace research save failed: {e}")
        return ToolResult(error=f"workspace research save failed: {e}")


async def handle_workspace_save(input: dict, ctx: ToolContext) -> ToolResult:
    """``workspace`` save dispatch. ``template="research"`` composes flat research
    params to a view (``_save_research_as_view``); otherwise a plain composed
    ``view`` dict is saved verbatim through ``handle_save_view`` unchanged —
    carrying its workflow-forward + persona-snapshot logic (#173)."""
    if input.get("template") == "research":
        return await _save_research_as_view(input, ctx)
    return await handle_save_view(input, ctx)


def _snapshot_workflow_persona(view: dict, ctx: ToolContext) -> None:
    """Fill unset ``workflow`` persona fields from the authoring conversation, so
    a later headless run reproduces the settings the view was composed under
    (issue #173). Snapshotting at save time makes the values explicit and
    survive conversation deletion. Explicit workflow values are never overwritten.
    """
    workflow = view.get("workflow") if isinstance(view, dict) else None
    if not isinstance(workflow, dict) or ctx.conversation_id is None:
        return
    from app.models.conversation import Conversation

    conv = (
        ctx.db.query(Conversation)
        .filter(Conversation.id == ctx.conversation_id)
        .first()
    )
    if conv is None:
        return
    for field in ("agent_slug", "model", "skill_slugs", "custom_instruction_slugs"):
        if not workflow.get(field) and getattr(conv, field):
            workflow[field] = getattr(conv, field)


async def handle_save_view(input: dict, ctx: ToolContext) -> ToolResult:
    """Validate and save a composed dashboard view; renders at /views/{slug}."""
    from app.lib.files import views as views_lib
    from app.lib.files.base import FrontmatterError, SlugError

    try:
        view = input["view"]
        # A workflow run rewrites its own view in place via save_view, but the
        # agent (led by the runner prompt) rarely re-sends the 'workflow' block —
        # and save_view is a full replace, so the automation would be destroyed
        # on first run and the view would drop off /workflows. Carry an existing
        # workflow forward when the payload omits one; an explicit workflow (edit)
        # still wins.
        if isinstance(view, dict) and not view.get("workflow"):
            existing = views_lib.get_view(input["slug"])
            if existing is not None and existing.workflow:
                view["workflow"] = dict(existing.workflow)
        _snapshot_workflow_persona(view, ctx)
        doc = views_lib.save_view(input["slug"], view)
        return ToolResult(
            output={
                "slug": doc.slug,
                "title": doc.title,
                "url": f"/views/{doc.slug}",
                "status": "saved",
            }
        )
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except (FrontmatterError, SlugError) as e:
        return ToolResult(error=str(e))
    except Exception as e:
        logger.error(f"save_view failed: {e}")
        return ToolResult(error=f"save_view failed: {e}")


async def handle_get_view(input: dict, ctx: ToolContext) -> ToolResult:
    """Read one view by slug, or list summaries when slug omitted."""
    from app.lib.files import views as views_lib

    slug = str(input.get("slug") or "").strip()
    if not slug:
        return ToolResult(
            output={"views": [v.summary() for v in views_lib.list_views()]}
        )
    doc = views_lib.get_view(slug)
    if doc is None:
        return ToolResult(output={"found": False, "slug": slug})
    return ToolResult(output=doc.to_dict())


# ---------------------------------------------------------------------------
# Persistent scripts (issue #91)
# ---------------------------------------------------------------------------


async def handle_save_script(input: dict, ctx: ToolContext) -> ToolResult:
    """Persist a reusable script; records the AST-derived tier (issue #91)."""
    from app.lib.agent import scripts
    from app.lib.files.base import SlugError

    try:
        m = scripts.save_script(
            input["slug"],
            input["code"],
            description=input.get("description", ""),
            params_schema=input.get("params_schema"),
            schedule=input.get("schedule"),
        )
        return ToolResult(
            output={
                "slug": m.slug,
                "tier": m.tier,
                "capabilities": m.capabilities,
                "schedule": m.schedule,
                "status": "saved",
            }
        )
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except SlugError as e:
        return ToolResult(error=str(e))
    except Exception as e:
        logger.error(f"save_script failed: {e}")
        return ToolResult(error=f"save_script failed: {e}")


async def handle_list_scripts(input: dict, ctx: ToolContext) -> ToolResult:
    """List saved scripts (manifest summaries, no source)."""
    from app.lib.agent import scripts

    return ToolResult(output={"scripts": [s.summary() for s in scripts.list_scripts()]})


async def handle_run_script(input: dict, ctx: ToolContext) -> ToolResult:
    """Re-run a saved script; mirrors execute_python's output shape (issue #91)."""
    from app.lib.agent import scripts

    try:
        result = await asyncio.to_thread(
            scripts.run_script, input["slug"], params=input.get("params")
        )
    except KeyError as e:
        return ToolResult(error=f"missing required field: {e}")
    except FileNotFoundError as e:
        return ToolResult(error=str(e))

    return ToolResult(
        output={
            "slug": input["slug"],
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "stdout_truncated": result.stdout_truncated,
            "stderr_truncated": result.stderr_truncated,
            "artifacts": result.artifacts,
            "duration_ms": result.duration_ms,
        }
    )
