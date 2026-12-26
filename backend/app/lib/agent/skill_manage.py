"""Agent-authored skills, usage tracking, and safe curation (Epic H3 / #129).

Hard invariants (ported from Hermes design in #129):
- **Namespace isolation:** agent-created skills always live under the ``agent-``
  slug prefix (``~/.nirvana/skills/agent-<slug>/SKILL.md``) with
  ``author: agent`` frontmatter. Human-authored / starter skills are untouchable
  by both ``skill_manage`` and the curator.
- **Recoverable archival only:** ``archive`` moves an agent skill into
  ``~/.nirvana/skills/_archived/<slug>/`` rather than deleting it.
- **Pinned skills never auto-archive:** setting ``pinned: true`` exempts a skill
  from stale-skill curation.
- **Usage telemetry:** every ``skill(slug)`` load records count + timestamp in
  ``~/.nirvana/skills/_usage.json`` to inform curation.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.lib.agent.tool_protocol import ToolClassification, ToolContext, ToolResult
from app.lib.files import base as files_base
from app.lib.files import skills as skills_files
from app.lib.files.base import FrontmatterError, SlugError, validate_slug

logger = logging.getLogger(__name__)

AGENT_SKILL_PREFIX = "agent-"
_ARCHIVED_DIR = "_archived"
_USAGE_FILE = "_usage.json"
_ALLOWED_SUBDIRS = frozenset({"references", "scripts", "templates"})
_usage_lock = threading.Lock()


def _skills_root() -> Path:
    return files_base.kind_root("skills")


def _archived_root() -> Path:
    root = _skills_root() / _ARCHIVED_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def _usage_path() -> Path:
    return _skills_root() / _USAGE_FILE


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_agent_slug(raw_slug: str) -> str:
    slug = (raw_slug or "").strip().lower()
    if not slug.startswith(AGENT_SKILL_PREFIX):
        slug = f"{AGENT_SKILL_PREFIX}{slug}"
    validate_slug(slug)
    return slug


def _is_agent_owned(skill: skills_files.Skill) -> bool:
    return (
        skill.slug.startswith(AGENT_SKILL_PREFIX)
        and skill.raw_frontmatter.get("author") == "agent"
    )


def _require_agent_skill(slug: str) -> skills_files.Skill:
    validate_slug(slug)
    if not slug.startswith(AGENT_SKILL_PREFIX):
        raise PermissionError(
            f"Skill '{slug}' is human-authored and cannot be modified by skill_manage."
        )
    skill = skills_files.get_skill(slug)
    if skill is None:
        raise FileNotFoundError(f"Agent skill '{slug}' not found.")
    if not _is_agent_owned(skill):
        raise PermissionError(
            f"Skill '{slug}' is not agent-authored and cannot be modified."
        )
    return skill


def _resolve_aux_file(skill_dir: Path, rel_path: str) -> Path:
    """Resolve a safe path inside references/, scripts/, or templates/."""
    raw = (rel_path or "").strip().lstrip("/")
    parts = Path(raw).parts
    if len(parts) < 2 or parts[0] not in _ALLOWED_SUBDIRS:
        raise ValueError(
            "Auxiliary files must live under references/, scripts/, or templates/ "
            "(SKILL.md is edited via patch)."
        )
    if any(p in ("..", ".") for p in parts):
        raise ValueError("Path traversal is not allowed.")
    resolved_root = skill_dir.resolve()
    target = (skill_dir / Path(*parts)).resolve()
    if resolved_root not in target.parents:
        raise ValueError("Path escapes skill directory.")
    return target


# ---------------------------------------------------------------------------
# Usage tracking
# ---------------------------------------------------------------------------


def record_skill_usage(slug: str) -> dict[str, Any]:
    """Increment invocation count and timestamp for *slug*."""
    with _usage_lock:
        path = _usage_path()
        data = _read_usage_unlocked(path)
        entry = data.get(slug) or {"count": 0, "last_used_at": None}
        entry["count"] = int(entry.get("count", 0)) + 1
        entry["last_used_at"] = _now_iso()
        data[slug] = entry
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2, sort_keys=True))
        except OSError:
            logger.warning("skill_usage: failed to persist usage for %s", slug)
        return dict(entry)


def _read_usage_unlocked(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text())
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def get_skill_usage() -> dict[str, dict[str, Any]]:
    with _usage_lock:
        return _read_usage_unlocked(_usage_path())


# ---------------------------------------------------------------------------
# Curation (never deletes; never touches human or pinned skills)
# ---------------------------------------------------------------------------


def curate_agent_skills(
    *, stale_days: int = 30, now: datetime | None = None
) -> dict[str, list[str]]:
    """Archive unpinned agent-authored skills unused for *stale_days*."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max(1, int(stale_days)))
    usage = get_skill_usage()

    archived: list[str] = []
    skipped_pinned: list[str] = []
    kept: list[str] = []

    for skill in skills_files.list_skills():
        if not _is_agent_owned(skill):
            continue
        if bool(skill.raw_frontmatter.get("pinned", False)):
            skipped_pinned.append(skill.slug)
            continue

        last_ts = (usage.get(skill.slug) or {}).get("last_used_at") or skill.raw_frontmatter.get(
            "created_at"
        )
        if last_ts:
            try:
                dt = datetime.fromisoformat(str(last_ts))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except ValueError:
                dt = datetime.fromtimestamp(skill.path.stat().st_mtime, tz=timezone.utc)
        else:
            dt = datetime.fromtimestamp(skill.path.stat().st_mtime, tz=timezone.utc)

        if dt < cutoff:
            _archive_dir(skill.slug, skill.dir)
            archived.append(skill.slug)
        else:
            kept.append(skill.slug)

    if archived:
        files_base.invalidate_caches("skills")

    return {
        "archived": archived,
        "skipped_pinned": skipped_pinned,
        "kept": kept,
    }


def _archive_dir(slug: str, src: Path) -> Path:
    dst = _archived_root() / slug
    if dst.exists():
        shutil.rmtree(dst)
    shutil.move(str(src), str(dst))
    return dst


# ---------------------------------------------------------------------------
# Tool classification & handler
# ---------------------------------------------------------------------------


SKILL_MANAGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "op": {
            "type": "string",
            "enum": [
                "create",
                "patch",
                "archive",
                "unarchive",
                "pin",
                "unpin",
                "write_file",
                "remove_file",
                "usage",
            ],
            "description": "Skill lifecycle action.",
        },
        "slug": {
            "type": "string",
            "description": (
                "Skill slug. Agent skills are namespaced with 'agent-' "
                "(auto-prefixed on create); human-authored skills cannot be modified."
            ),
        },
        "name": {"type": "string", "description": "Human-readable skill title (create/patch)."},
        "description": {
            "type": "string",
            "description": "One-line catalog description (create/patch).",
        },
        "body": {
            "type": "string",
            "description": "Full markdown instructions body (create or full replace in patch).",
        },
        "old_text": {
            "type": "string",
            "description": "Exact substring to replace inside SKILL.md body (patch).",
        },
        "new_text": {
            "type": "string",
            "description": "Replacement text for old_text (patch).",
        },
        "path": {
            "type": "string",
            "description": "Relative file path under references/, scripts/, or templates/.",
        },
        "content": {
            "type": "string",
            "description": "File content for write_file.",
        },
    },
    "required": ["op"],
}


def classify_skill_manage(tool_input: dict[str, Any]) -> ToolClassification:
    op = str((tool_input or {}).get("op") or "").strip().lower()
    if op == "usage":
        return ToolClassification.READ
    return ToolClassification.WRITE


async def handle_skill_manage(input: dict[str, Any], ctx: ToolContext) -> ToolResult:
    op = str(input.get("op") or "").strip().lower()
    if not op:
        return ToolResult(error="skill_manage requires 'op'.")

    if op == "usage":
        return ToolResult(output={"usage": get_skill_usage()})

    raw_slug = str(input.get("slug") or "").strip()
    if not raw_slug:
        return ToolResult(error=f"skill_manage op '{op}' requires 'slug'.")

    try:
        if op == "create":
            slug = _normalize_agent_slug(raw_slug)
            existing = skills_files.get_skill(slug)
            if existing is not None:
                return ToolResult(
                    error=f"Agent skill '{slug}' already exists; use op='patch' to update it."
                )
            name = str(input.get("name") or slug).strip()
            description = str(input.get("description") or "").strip()
            body = str(input.get("body") or "").strip()
            if not description or not body:
                return ToolResult(
                    error="skill_manage create requires non-empty 'description' and 'body'."
                )
            meta = {
                "name": name,
                "description": description,
                "author": "agent",
                "pinned": False,
                "created_at": _now_iso(),
            }
            saved = skills_files.save_skill(slug, meta, body)
            return ToolResult(
                output={"op": "create", "slug": saved.slug, "name": saved.name, "status": "created"}
            )

        if op == "unarchive":
            slug = _normalize_agent_slug(raw_slug)
            src = _archived_root() / slug
            if not src.is_dir():
                return ToolResult(error=f"Archived skill '{slug}' not found.")
            dst = _skills_root() / slug
            if dst.exists():
                return ToolResult(error=f"Active skill '{slug}' already exists.")
            shutil.move(str(src), str(dst))
            files_base.invalidate_caches("skills")
            return ToolResult(output={"op": "unarchive", "slug": slug, "status": "restored"})

        skill = _require_agent_skill(raw_slug)

        if op == "patch":
            meta = dict(skill.raw_frontmatter)
            if input.get("name"):
                meta["name"] = str(input["name"]).strip()
            if input.get("description"):
                meta["description"] = str(input["description"]).strip()
            body = skill.body
            if "body" in input and input["body"] is not None:
                body = str(input["body"])
            elif "old_text" in input:
                old_text = str(input["old_text"])
                new_text = str(input.get("new_text") or "")
                if old_text not in body:
                    return ToolResult(
                        error=f"old_text not found in skill '{skill.slug}'."
                    )
                body = body.replace(old_text, new_text, 1)
            meta["updated_at"] = _now_iso()
            saved = skills_files.save_skill(skill.slug, meta, body)
            return ToolResult(
                output={"op": "patch", "slug": saved.slug, "status": "updated"}
            )

        if op == "archive":
            _archive_dir(skill.slug, skill.dir)
            files_base.invalidate_caches("skills")
            return ToolResult(
                output={"op": "archive", "slug": skill.slug, "status": "archived"}
            )

        if op in ("pin", "unpin"):
            meta = dict(skill.raw_frontmatter)
            meta["pinned"] = op == "pin"
            skills_files.save_skill(skill.slug, meta, skill.body)
            return ToolResult(
                output={
                    "op": op,
                    "slug": skill.slug,
                    "pinned": meta["pinned"],
                    "status": "updated",
                }
            )

        if op == "write_file":
            rel_path = str(input.get("path") or "")
            content = str(input.get("content") or "")
            target = _resolve_aux_file(skill.dir, rel_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
            files_base.invalidate_caches("skills")
            return ToolResult(
                output={
                    "op": "write_file",
                    "slug": skill.slug,
                    "path": rel_path,
                    "status": "written",
                }
            )

        if op == "remove_file":
            rel_path = str(input.get("path") or "")
            target = _resolve_aux_file(skill.dir, rel_path)
            if not target.is_file():
                return ToolResult(error=f"File '{rel_path}' not found in '{skill.slug}'.")
            target.unlink()
            files_base.invalidate_caches("skills")
            return ToolResult(
                output={
                    "op": "remove_file",
                    "slug": skill.slug,
                    "path": rel_path,
                    "status": "removed",
                }
            )

        return ToolResult(error=f"Unknown skill_manage op '{op}'.")
    except (PermissionError, FileNotFoundError, ValueError, SlugError, FrontmatterError) as exc:
        return ToolResult(error=str(exc))
