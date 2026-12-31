"""Deep deletion & cascading harness cleanup for ~/.nirvana/ library files.

Deleting a skill, custom instruction, MCP server, agent, research note, or view
does more than unlink one file:
  1. Removes all associated on-disk assets (skill subdirs, archived copies,
     usage telemetry, research ``_assets/<slug>/``).
  2. Tombstones deleted starter items in ``config_manager["deleted_starters"]``
     so boot-time seeding never resurrects them.
  3. Strips dangling references from agent frontmatter (``default_skills``,
     ``default_custom_instructions``, ``default_mcp_servers``) and view
     workflows (``workflow.agent_slug``, ``workflow.skill_slugs``,
     ``workflow.custom_instruction_slugs``).
  4. Cleans DB rows when a session is available: ``Conversation`` bindings,
     ``Alert.on_trigger_view_slug``, and pending ``PendingAction`` rows for
     deleted MCP server tools (``mcp__<slug>__*``).
  5. Cleans harness config: removes ``mcp__<slug>__*`` rules from
     ``permissions`` and ``hooks.json``.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.lib.config_manager import config_manager
from app.lib.files import agents as agents_lib
from app.lib.files import base as files_base
from app.lib.files import instructions as ci_lib
from app.lib.files import mcp_servers as mcp_lib
from app.lib.files import research as research_lib
from app.lib.files import seed as seed_lib
from app.lib.files import skills as skills_lib
from app.lib.files import views as views_lib
from app.lib.files.base import FileKind, validate_slug

logger = logging.getLogger(__name__)


def _mcp_tool_prefix(slug: str) -> str:
    return f"mcp__{slug}__"


def _collect_disk_files(kind: FileKind, slug: str) -> list[str]:
    root = files_base.NIRVANA_ROOT
    found: list[str] = []
    if kind == "skills":
        sdir = files_base.slug_path("skills", slug)
        if sdir.is_dir():
            for p in sorted(sdir.rglob("*")):
                if p.is_file():
                    found.append(str(p.relative_to(root)))
        arch = files_base.kind_root("skills") / "_archived" / slug
        if arch.is_dir():
            found.append(str(arch.relative_to(root)) + "/")
    elif kind == "research":
        p = files_base.slug_path("research", slug)
        if p.is_file():
            found.append(str(p.relative_to(root)))
        assets = files_base.kind_root("research") / "_assets" / slug
        if assets.is_dir():
            for ap in sorted(assets.rglob("*")):
                if ap.is_file():
                    found.append(str(ap.relative_to(root)))
    else:
        p = files_base.slug_path(kind, slug)
        if p.is_file():
            found.append(str(p.relative_to(root)))
    return found


def _find_referencing_agents(kind: FileKind, slug: str) -> list[dict[str, str]]:
    field_map = {
        "skills": "default_skills",
        "custom-instructions": "default_custom_instructions",
        "mcp-servers": "default_mcp_servers",
    }
    field = field_map.get(kind)
    if not field:
        return []
    refs: list[dict[str, str]] = []
    for agent in agents_lib.list_agents():
        vals = getattr(agent, field, []) or []
        if slug in vals:
            refs.append({"slug": agent.slug, "name": agent.name, "field": field})
    return refs


def _find_referencing_views(kind: FileKind, slug: str) -> list[dict[str, str]]:
    refs: list[dict[str, str]] = []
    for view in views_lib.list_views():
        wf = view.workflow
        if not isinstance(wf, dict):
            continue
        if kind == "agents" and wf.get("agent_slug") == slug:
            refs.append({"slug": view.slug, "title": view.title, "field": "workflow.agent_slug"})
        elif kind == "skills" and slug in (wf.get("skill_slugs") or []):
            refs.append({"slug": view.slug, "title": view.title, "field": "workflow.skill_slugs"})
        elif kind == "custom-instructions" and slug in (wf.get("custom_instruction_slugs") or []):
            refs.append(
                {
                    "slug": view.slug,
                    "title": view.title,
                    "field": "workflow.custom_instruction_slugs",
                }
            )
    return refs


def _find_permission_rules(kind: FileKind, slug: str) -> list[dict[str, str]]:
    if kind != "mcp-servers":
        return []
    prefix = _mcp_tool_prefix(slug)
    perms = config_manager.get("permissions", {}) or {}
    hits: list[dict[str, str]] = []
    for bucket in ("allow", "deny"):
        for pat in perms.get(bucket, []) or []:
            if isinstance(pat, str) and (pat.startswith(prefix) or prefix in pat):
                hits.append({"bucket": bucket, "pattern": pat})
    return hits


def _find_hook_rules(kind: FileKind, slug: str) -> int:
    if kind != "mcp-servers":
        return 0
    prefix = _mcp_tool_prefix(slug)
    hooks_path = files_base.NIRVANA_ROOT / "hooks.json"
    if not hooks_path.is_file():
        return 0
    try:
        data = json.loads(hooks_path.read_text())
    except (OSError, json.JSONDecodeError):
        return 0
    if not isinstance(data, dict):
        return 0
    count = 0
    for entries in data.values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            matcher = str((entry or {}).get("matcher") or "")
            if prefix in matcher:
                count += 1
    return count


def _has_usage_entry(kind: FileKind, slug: str) -> bool:
    if kind != "skills":
        return False
    usage_path = files_base.kind_root("skills") / "_usage.json"
    if not usage_path.is_file():
        return False
    try:
        data = json.loads(usage_path.read_text())
        return isinstance(data, dict) and slug in data
    except (OSError, json.JSONDecodeError):
        return False


def _inspect_db_references(
    kind: FileKind, slug: str, db: Session | None
) -> tuple[int, list[dict[str, Any]], int]:
    """Return ``(conversation_count, alerts_list, pending_action_count)``."""
    if db is None:
        return 0, [], 0

    conv_count = 0
    alerts_list: list[dict[str, Any]] = []
    pending_count = 0

    try:
        from app.models.conversation import Conversation

        if kind == "agents":
            conv_count = (
                db.query(Conversation).filter(Conversation.agent_slug == slug).count()
            )
        elif kind in ("skills", "custom-instructions", "mcp-servers"):
            col_name = {
                "skills": "skill_slugs",
                "custom-instructions": "custom_instruction_slugs",
                "mcp-servers": "mcp_server_slugs",
            }[kind]
            for conv in db.query(Conversation).all():
                vals = getattr(conv, col_name, None) or []
                if isinstance(vals, list) and slug in vals:
                    conv_count += 1
    except Exception:
        logger.debug("cleanup: skipping conversation scan", exc_info=True)

    if kind == "views":
        try:
            from app.models.alert import Alert

            rows = (
                db.query(Alert).filter(Alert.on_trigger_view_slug == slug).all()
            )
            alerts_list = [{"id": a.id, "symbol": a.symbol} for a in rows]
        except Exception:
            logger.debug("cleanup: skipping alert scan", exc_info=True)

    if kind == "mcp-servers":
        try:
            from app.models.pending_action import PendingAction

            prefix = _mcp_tool_prefix(slug)
            pending_count = (
                db.query(PendingAction)
                .filter(
                    PendingAction.status == "pending",
                    PendingAction.action_type.like(f"{prefix}%"),
                )
                .count()
            )
        except Exception:
            logger.debug("cleanup: skipping pending_action scan", exc_info=True)

    return conv_count, alerts_list, pending_count


def _describe_harness_effects(
    kind: FileKind,
    slug: str,
    *,
    is_starter: bool,
    ref_agents: list[dict[str, str]],
    ref_views: list[dict[str, str]],
    conv_count: int,
    alerts: list[dict[str, Any]],
    scheduled_job: bool,
    perm_rules: list[dict[str, str]],
    hook_count: int,
    pending_actions: int,
) -> list[str]:
    effects: list[str] = []
    if kind == "skills":
        effects.append(
            f"Removes skill '{slug}' (SKILL.md + any scripts/references/templates) from the skill catalog and blocks `skill(slug=\"{slug}\")`."
        )
        remaining = [s for s in skills_lib.list_skills() if s.slug != slug]
        if not remaining:
            effects.append(
                "This is the last skill — the `skill` tool will also be pruned from the agent tool pool until a new skill is added."
            )
    elif kind == "mcp-servers":
        effects.append(
            f"Unmounts all `mcp__{slug}__*` tools from the agent harness tool pool immediately."
        )
    elif kind == "custom-instructions":
        effects.append(
            f"Stops injecting instruction '{slug}' into session system prompts."
        )
    elif kind == "agents":
        effects.append(
            f"Removes agent persona '{slug}'; bound threads fall back to the plain agent-less harness."
        )
    elif kind == "views":
        effects.append(f"Deletes dashboard view '{slug}'.")
        if scheduled_job:
            effects.append("Removes its recurring background workflow schedule.")
    elif kind == "research":
        effects.append(f"Deletes research note '{slug}' and any attached chart/table assets.")

    if ref_agents:
        names = ", ".join(a["slug"] for a in ref_agents)
        effects.append(f"Strips reference from agent definition(s): {names}.")
    if ref_views:
        names = ", ".join(v["slug"] for v in ref_views)
        effects.append(f"Strips reference from view workflow(s): {names}.")
    if conv_count:
        effects.append(f"Unbinds from {conv_count} existing conversation(s).")
    if alerts:
        effects.append(
            f"Resets {len(alerts)} alert trigger(s) referencing this view back to notify."
        )
    if perm_rules:
        effects.append(f"Removes {len(perm_rules)} matching permission rule(s).")
    if hook_count:
        effects.append(f"Removes {hook_count} matching lifecycle hook rule(s).")
    if pending_actions:
        effects.append(f"Cancels {pending_actions} pending tool confirmation(s).")
    if is_starter:
        effects.append(
            "Marks starter as deleted so it will not be re-seeded on restart (can be restored via Reset Starters)."
        )
    return effects


def inspect_delete_impact(
    kind: FileKind, slug: str, db: Session | None = None
) -> dict[str, Any]:
    """Compute a complete pre-delete impact preview for ``kind/slug``."""
    validate_slug(slug)
    disk_files = _collect_disk_files(kind, slug)
    ref_agents = _find_referencing_agents(kind, slug)
    ref_views = _find_referencing_views(kind, slug)
    conv_count, alerts, pending_actions = _inspect_db_references(kind, slug, db)
    perm_rules = _find_permission_rules(kind, slug)
    hook_count = _find_hook_rules(kind, slug)
    usage_entry = _has_usage_entry(kind, slug)
    is_starter = seed_lib.is_starter(kind, slug)

    scheduled_job = False
    if kind == "views":
        v = views_lib.get_view(slug)
        wf = (v.workflow or {}) if v else {}
        sched = wf.get("schedule") if isinstance(wf, dict) else None
        scheduled_job = bool(
            isinstance(sched, dict) and sched.get("type") == views_lib.SCHEDULE_TYPE_RECURRING
        )

    return {
        "kind": kind,
        "slug": slug,
        "is_starter": is_starter,
        "files": disk_files,
        "referencing_agents": ref_agents,
        "referencing_views": ref_views,
        "referencing_conversations": conv_count,
        "referencing_alerts": alerts,
        "scheduled_job": scheduled_job,
        "permission_rules": perm_rules,
        "hook_rules": hook_count,
        "pending_actions": pending_actions,
        "usage_entry": usage_entry,
        "harness_effects": _describe_harness_effects(
            kind,
            slug,
            is_starter=is_starter,
            ref_agents=ref_agents,
            ref_views=ref_views,
            conv_count=conv_count,
            alerts=alerts,
            scheduled_job=scheduled_job,
            perm_rules=perm_rules,
            hook_count=hook_count,
            pending_actions=pending_actions,
        ),
    }


def _strip_agent_refs(kind: FileKind, slug: str) -> list[str]:
    field_map = {
        "skills": "default_skills",
        "custom-instructions": "default_custom_instructions",
        "mcp-servers": "default_mcp_servers",
    }
    field = field_map.get(kind)
    if not field:
        return []
    updated: list[str] = []
    for agent in agents_lib.list_agents():
        vals = list(getattr(agent, field, []) or [])
        if slug not in vals:
            continue
        meta = dict(agent.raw_frontmatter)
        meta[field] = [v for v in vals if v != slug]
        agents_lib.save_agent(agent.slug, meta, agent.body)
        updated.append(agent.slug)
    return updated


def _strip_view_refs(kind: FileKind, slug: str) -> list[str]:
    updated: list[str] = []
    for view in views_lib.list_views():
        wf = view.workflow
        if not isinstance(wf, dict):
            continue
        raw = json.loads(json.dumps(view.raw))
        raw_wf = raw.get("workflow")
        if not isinstance(raw_wf, dict):
            continue
        changed = False
        if kind == "agents" and raw_wf.get("agent_slug") == slug:
            raw_wf.pop("agent_slug", None)
            changed = True
        elif kind == "skills" and isinstance(raw_wf.get("skill_slugs"), list):
            if slug in raw_wf["skill_slugs"]:
                raw_wf["skill_slugs"] = [s for s in raw_wf["skill_slugs"] if s != slug]
                changed = True
        elif kind == "custom-instructions" and isinstance(
            raw_wf.get("custom_instruction_slugs"), list
        ):
            if slug in raw_wf["custom_instruction_slugs"]:
                raw_wf["custom_instruction_slugs"] = [
                    s for s in raw_wf["custom_instruction_slugs"] if s != slug
                ]
                changed = True
        if changed:
            views_lib.save_view(view.slug, raw)
            updated.append(view.slug)
    return updated


def _clean_skill_artifacts(slug: str) -> None:
    arch = files_base.kind_root("skills") / "_archived" / slug
    if arch.is_dir():
        shutil.rmtree(arch, ignore_errors=True)
    usage_path = files_base.kind_root("skills") / "_usage.json"
    if usage_path.is_file():
        try:
            data = json.loads(usage_path.read_text())
            if isinstance(data, dict) and slug in data:
                data.pop(slug, None)
                usage_path.write_text(json.dumps(data, indent=2, sort_keys=True))
        except (OSError, json.JSONDecodeError):
            logger.warning("cleanup: failed to prune _usage.json for skill '%s'", slug)


def _clean_research_assets(slug: str) -> None:
    assets = files_base.kind_root("research") / "_assets" / slug
    if assets.is_dir():
        shutil.rmtree(assets, ignore_errors=True)


def _clean_mcp_harness_configs(slug: str) -> None:
    prefix = _mcp_tool_prefix(slug)
    perms = config_manager.get("permissions", {}) or {}
    allow = list(perms.get("allow", []) or [])
    deny = list(perms.get("deny", []) or [])
    new_allow = [p for p in allow if not (isinstance(p, str) and (p.startswith(prefix) or prefix in p))]
    new_deny = [p for p in deny if not (isinstance(p, str) and (p.startswith(prefix) or prefix in p))]
    if new_allow != allow or new_deny != deny:
        from app.lib.files import config_files

        config_files._save_permissions({"allow": new_allow, "deny": new_deny})

    hooks_path = files_base.NIRVANA_ROOT / "hooks.json"
    if hooks_path.is_file():
        try:
            data = json.loads(hooks_path.read_text())
            if isinstance(data, dict):
                changed = False
                for ev, entries in list(data.items()):
                    if not isinstance(entries, list):
                        continue
                    filtered = [
                        e
                        for e in entries
                        if prefix not in str((e or {}).get("matcher") or "")
                    ]
                    if len(filtered) != len(entries):
                        data[ev] = filtered
                        changed = True
                if changed:
                    hooks_path.write_text(json.dumps(data, indent=2) + "\n")
        except (OSError, json.JSONDecodeError):
            logger.warning("cleanup: failed to prune hooks.json for mcp '%s'", slug)


def _clean_db_references(kind: FileKind, slug: str, db: Session | None) -> None:
    if db is None:
        return
    dirty = False
    try:
        from app.models.conversation import Conversation

        if kind == "agents":
            rows = db.query(Conversation).filter(Conversation.agent_slug == slug).all()
            for conv in rows:
                conv.agent_slug = None
                dirty = True
        elif kind in ("skills", "custom-instructions", "mcp-servers"):
            col_name = {
                "skills": "skill_slugs",
                "custom-instructions": "custom_instruction_slugs",
                "mcp-servers": "mcp_server_slugs",
            }[kind]
            for conv in db.query(Conversation).all():
                vals = getattr(conv, col_name, None)
                if isinstance(vals, list) and slug in vals:
                    cleaned = [v for v in vals if v != slug]
                    setattr(conv, col_name, cleaned or None)
                    dirty = True
    except Exception:
        logger.debug("cleanup: skipping conversation cleanup", exc_info=True)

    if kind == "views":
        try:
            from app.models.alert import Alert

            rows = db.query(Alert).filter(Alert.on_trigger_view_slug == slug).all()
            for alert in rows:
                alert.on_trigger_view_slug = None
                if alert.on_trigger == "run_workflow":
                    alert.on_trigger = "notify"
                dirty = True
        except Exception:
            logger.debug("cleanup: skipping alert cleanup", exc_info=True)

    if kind == "mcp-servers":
        try:
            from app.models.pending_action import PendingAction

            prefix = _mcp_tool_prefix(slug)
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            rows = (
                db.query(PendingAction)
                .filter(
                    PendingAction.status == "pending",
                    PendingAction.action_type.like(f"{prefix}%"),
                )
                .all()
            )
            for pa in rows:
                pa.status = "rejected"
                pa.resolved_at = now
                dirty = True
        except Exception:
            logger.debug("cleanup: skipping pending_action cleanup", exc_info=True)

    if dirty:
        try:
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("cleanup: DB commit failed during deep delete", exc_info=True)


def deep_delete(kind: FileKind, slug: str, db: Session | None = None) -> bool:
    """Delete ``kind/slug`` and clean up all harness, config, and DB references."""
    validate_slug(slug)

    if kind == "agents":
        removed = agents_lib.delete_agent(slug)
    elif kind == "skills":
        removed = skills_lib.delete_skill(slug)
        if removed:
            _clean_skill_artifacts(slug)
    elif kind == "custom-instructions":
        removed = ci_lib.delete_instruction(slug)
    elif kind == "mcp-servers":
        removed = mcp_lib.delete_server(slug)
        if removed:
            _clean_mcp_harness_configs(slug)
            try:
                from app.lib.mcp.oauth import delete_oauth_state

                delete_oauth_state(slug)
            except Exception:
                logger.warning("cleanup: failed to delete oauth state for mcp '%s'", slug)
    elif kind == "research":
        removed = research_lib.delete_research(slug)
        if removed:
            _clean_research_assets(slug)
    elif kind == "views":
        removed = views_lib.delete_view(slug)
    else:
        return False

    if not removed:
        return False

    # Prevent boot seeder from resurrecting deleted starters.
    if seed_lib.is_starter(kind, slug):
        seed_lib.record_deleted_starter(kind, slug)

    # Strip cascading references in sibling files & DB rows.
    _strip_agent_refs(kind, slug)
    _strip_view_refs(kind, slug)
    _clean_db_references(kind, slug, db)
    return True
