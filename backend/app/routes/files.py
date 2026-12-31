"""File CRUD routes for ``~/.nirvana/{agents,skills,custom-instructions,mcp-servers}``.

Plan: 2026-05-05-agent-workspace-revised.md, Phase 2.

URL surface::

    GET    /api/files/<kind>                 list (summary)
    GET    /api/files/<kind>/<slug>          read one
    POST   /api/files/<kind>/<slug>          create
    PUT    /api/files/<kind>/<slug>          update
    DELETE /api/files/<kind>/<slug>          delete

``kind`` ∈ {agents, skills, custom-instructions, mcp-servers}. All slugs are
validated; frontmatter / JSON shape is checked on every write — strict per the
plan, "better than mysterious runtime issues".
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib.files import FrontmatterError, SlugError
from app.lib.files import agents as agents_lib
from app.lib.files import cleanup as cleanup_lib
from app.lib.files import config_files as config_lib
from app.lib.files import instructions as ci_lib
from app.lib.files import mcp_servers as mcp_lib
from app.lib.files import research as research_lib
from app.lib.files import skills as skills_lib
from app.lib.files import views as views_lib
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


_LIBRARY_KINDS = {
    "agents",
    "skills",
    "custom-instructions",
    "mcp-servers",
    "research",
    "views",
}
_KINDS = _LIBRARY_KINDS | {"config"}


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class AgentWriteRequest(BaseModel):
    frontmatter: dict[str, Any]
    body: str = ""


class InstructionWriteRequest(BaseModel):
    frontmatter: dict[str, Any]
    body: str = ""


class SkillWriteRequest(BaseModel):
    frontmatter: dict[str, Any]
    body: str = ""


class MCPServerWriteRequest(BaseModel):
    payload: dict[str, Any]


class ResearchWriteRequest(BaseModel):
    frontmatter: dict[str, Any]
    body: str = ""


class ViewWriteRequest(BaseModel):
    payload: dict[str, Any]


class RawWriteRequest(BaseModel):
    text: str


# ---------------------------------------------------------------------------
# Dispatch helpers
# ---------------------------------------------------------------------------


def _check_kind(kind: str) -> None:
    if kind not in _KINDS:
        raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _list_for_kind(kind: str) -> list[dict[str, Any]]:
    if kind == "agents":
        return [
            {
                "slug": a.slug,
                "name": a.name,
                "description": a.description,
                "icon": a.icon,
                "model": a.model,
                "default_skills": list(a.default_skills or []),
                "default_custom_instructions": list(
                    a.default_custom_instructions or []
                ),
                "default_mcp_servers": list(a.default_mcp_servers or []),
            }
            for a in agents_lib.list_agents()
        ]
    if kind == "skills":
        return [
            {
                "slug": s.slug,
                "name": s.name,
                "description": s.description,
                "has_references": s.has_references,
                "has_scripts": s.has_scripts,
            }
            for s in skills_lib.list_skills()
        ]
    if kind == "custom-instructions":
        return [
            {"slug": c.slug, "name": c.name, "description": c.description}
            for c in ci_lib.list_instructions()
        ]
    if kind == "mcp-servers":
        return [m.to_dict() for m in mcp_lib.list_servers()]
    if kind == "research":
        return [r.summary() for r in research_lib.list_research()]
    if kind == "views":
        return [v.summary() for v in views_lib.list_views()]
    if kind == "config":
        return config_lib.list_config_files()
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _read_one(kind: str, slug: str) -> dict[str, Any]:
    try:
        if kind == "agents":
            obj = agents_lib.load_agent_strict(slug)
            return obj.to_dict()
        if kind == "skills":
            obj = skills_lib.load_strict(slug)
            return obj.to_dict()
        if kind == "custom-instructions":
            obj = ci_lib.load_strict(slug)
            return obj.to_dict()
        if kind == "mcp-servers":
            return mcp_lib.load_strict(slug).to_dict()
        if kind == "research":
            return research_lib.load_strict(slug).to_dict()
        if kind == "views":
            return views_lib.load_strict(slug).to_dict()
        if kind == "config":
            return config_lib.read_config(slug)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"{kind}/{slug} not found")
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _write(kind: str, slug: str, body: Any, *, create: bool) -> dict[str, Any]:
    try:
        if kind == "agents":
            req = AgentWriteRequest.model_validate(body)
            return agents_lib.save_agent(slug, req.frontmatter, req.body).to_dict()
        if kind == "skills":
            req = SkillWriteRequest.model_validate(body)
            return skills_lib.save_skill(slug, req.frontmatter, req.body).to_dict()
        if kind == "custom-instructions":
            req = InstructionWriteRequest.model_validate(body)
            return ci_lib.save_instruction(slug, req.frontmatter, req.body).to_dict()
        if kind == "mcp-servers":
            req = MCPServerWriteRequest.model_validate(body)
            return mcp_lib.save_server(slug, req.payload).to_dict()
        if kind == "research":
            req = ResearchWriteRequest.model_validate(body)
            return research_lib.save_research(slug, req.frontmatter, req.body).to_dict()
        if kind == "views":
            req = ViewWriteRequest.model_validate(body)
            return views_lib.save_view(slug, req.payload).to_dict()
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FrontmatterError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _read_raw(kind: str, slug: str) -> str:
    """Return the on-disk file text verbatim for the editor."""
    if kind == "agents":
        return agents_lib.read_text(slug)
    if kind == "skills":
        return skills_lib.read_text(slug)
    if kind == "custom-instructions":
        return ci_lib.read_text(slug)
    if kind == "mcp-servers":
        return mcp_lib.read_text(slug)
    if kind == "research":
        return research_lib.read_text(slug)
    if kind == "views":
        return views_lib.read_text(slug)
    if kind == "config":
        return config_lib.read_text(slug)
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _write_raw(kind: str, slug: str, text: str) -> str:
    """Persist editor text verbatim; loaders validate frontmatter / JSON shape."""
    if kind == "agents":
        agents_lib.save_agent_text(slug, text)
        return text
    if kind == "skills":
        skills_lib.save_skill_text(slug, text)
        return text
    if kind == "custom-instructions":
        ci_lib.save_instruction_text(slug, text)
        return text
    if kind == "mcp-servers":
        mcp_lib.save_server_text(slug, text)
        return text
    if kind == "research":
        research_lib.save_research_text(slug, text)
        return text
    if kind == "views":
        views_lib.save_view_text(slug, text)
        return text
    if kind == "config":
        return config_lib.save_config_text(slug, text)
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _delete(kind: str, slug: str, db: Session | None = None) -> bool:
    if kind == "config":
        raise HTTPException(
            status_code=400,
            detail="System config files cannot be deleted; use reset instead.",
        )
    if kind in _LIBRARY_KINDS:
        return cleanup_lib.deep_delete(kind, slug, db=db)  # type: ignore[arg-type]
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _exists(kind: str, slug: str) -> bool:
    if kind == "agents":
        return agents_lib.get_agent(slug) is not None
    if kind == "skills":
        return skills_lib.get_skill(slug) is not None
    if kind == "custom-instructions":
        return ci_lib.get_instruction(slug) is not None
    if kind == "mcp-servers":
        return mcp_lib.get_server(slug) is not None
    if kind == "research":
        return research_lib.get_research(slug) is not None
    if kind == "views":
        return views_lib.get_view(slug) is not None
    return False


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/research/by-symbol/{symbol}")
async def read_research_by_symbol(
    symbol: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Convenience lookup for dashboard surfaces (Research tab)."""
    doc = research_lib.get_research_by_symbol(symbol)
    if doc is None:
        raise HTTPException(
            status_code=404, detail=f"no research for symbol {symbol!r}"
        )
    return doc.to_dict()


@router.post("/views/{slug}/run")
async def run_view_workflow_endpoint(
    slug: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Start a view's scheduled workflow as a headless agent run (async).

    404 if the view has no ``workflow``; 409 if a run is already in progress.
    """
    from app.lib import views_runner

    try:
        run = views_runner.start_view_run(slug)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except views_runner.NoWorkflowError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except views_runner.RunInProgressError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    # The run may already be racing to completion in its thread; the POST
    # contract is simply that a run was started — poll the status endpoint.
    return {"status": "started", "run_id": run.run_id}


@router.get("/views/{slug}/run/{run_id}")
async def get_view_run_status(
    slug: str,
    run_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Poll a view run's status (``started | completed | failed``)."""
    from app.lib import views_runner

    run = views_runner.get_run(run_id)
    if run is None or run.slug != slug:
        raise HTTPException(status_code=404, detail=f"run {run_id!r} not found")
    return run.to_dict()


@router.post("/config/{slug}/reset")
async def reset_config_file(
    slug: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Reset one system config file back to defaults (preserves API keys)."""
    try:
        text = config_lib.reset_config(slug)
    except SlugError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"kind": "config", "slug": slug, "text": text}


@router.get("/skills/{slug}/tree")
async def list_skill_files(
    slug: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List SKILL.md and all auxiliary files inside a skill directory."""
    try:
        return skills_lib.list_skill_tree(slug)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"skills/{slug} not found")
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/skills/{slug}/files/{subpath:path}")
async def read_skill_subfile(
    slug: str,
    subpath: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        text = skills_lib.read_subfile(slug, subpath)
    except FileNotFoundError:
        raise HTTPException(
            status_code=404, detail=f"skills/{slug}/{subpath} not found"
        )
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"kind": "skills", "slug": slug, "subpath": subpath, "text": text}


@router.put("/skills/{slug}/files/{subpath:path}")
async def update_skill_subfile(
    slug: str,
    subpath: str,
    payload: RawWriteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        skills_lib.write_subfile(slug, subpath, payload.text)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"skills/{slug} not found")
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FrontmatterError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"kind": "skills", "slug": slug, "subpath": subpath, "text": payload.text}


@router.post("/skills/{slug}/files/{subpath:path}", status_code=201)
async def create_skill_subfile(
    slug: str,
    subpath: str,
    payload: RawWriteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        skills_lib.write_subfile(slug, subpath, payload.text)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"skills/{slug} not found")
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FrontmatterError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"kind": "skills", "slug": slug, "subpath": subpath, "text": payload.text}


@router.delete("/skills/{slug}/files/{subpath:path}", status_code=204)
async def delete_skill_subfile(
    slug: str,
    subpath: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        removed = skills_lib.delete_subfile(slug, subpath)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"skills/{slug} not found")
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not removed:
        raise HTTPException(
            status_code=404, detail=f"skills/{slug}/{subpath} not found"
        )
    return None


@router.get("/{kind}/{slug}/impact")
async def get_delete_impact(
    kind: str,
    slug: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Preview everything that will be removed or cleaned up if kind/slug is deleted."""
    if kind not in _LIBRARY_KINDS:
        raise HTTPException(status_code=404, detail=f"unknown library kind {kind!r}")
    if not _exists(kind, slug):
        raise HTTPException(status_code=404, detail=f"{kind}/{slug} not found")
    try:
        return cleanup_lib.inspect_delete_impact(kind, slug, db=db)  # type: ignore[arg-type]
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{kind}")
async def list_files(
    kind: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_kind(kind)
    return _list_for_kind(kind)


@router.get("/{kind}/{slug}")
async def read_file(
    kind: str,
    slug: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_kind(kind)
    try:
        return _read_one(kind, slug)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{kind}/{slug}/raw")
async def read_file_raw(
    kind: str,
    slug: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Raw on-disk text for the Monaco editor."""
    _check_kind(kind)
    try:
        text = _read_raw(kind, slug)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"{kind}/{slug} not found")
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"kind": kind, "slug": slug, "text": text}


@router.put("/{kind}/{slug}/raw")
async def update_file_raw(
    kind: str,
    slug: str,
    payload: RawWriteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Save editor text verbatim after frontmatter / JSON validation."""
    _check_kind(kind)
    try:
        saved_text = _write_raw(kind, slug, payload.text)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FrontmatterError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"kind": kind, "slug": slug, "text": saved_text}


@router.post("/{kind}/{slug}/raw", status_code=201)
async def create_file_raw(
    kind: str,
    slug: str,
    payload: RawWriteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create from raw text; powers New / Duplicate / Rename in the sidebar."""
    _check_kind(kind)
    if kind == "config":
        raise HTTPException(
            status_code=400, detail="System config files cannot be created dynamically"
        )
    if _exists(kind, slug):
        raise HTTPException(status_code=409, detail=f"{kind}/{slug} already exists")
    try:
        saved_text = _write_raw(kind, slug, payload.text)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FrontmatterError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"kind": kind, "slug": slug, "text": saved_text}


@router.post("/{kind}/{slug}", status_code=201)
async def create_file(
    kind: str,
    slug: str,
    payload: Any = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_kind(kind)
    if _exists(kind, slug):
        raise HTTPException(status_code=409, detail=f"{kind}/{slug} already exists")
    return _write(kind, slug, payload, create=True)


@router.put("/{kind}/{slug}")
async def update_file(
    kind: str,
    slug: str,
    payload: Any = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_kind(kind)
    return _write(kind, slug, payload, create=False)


@router.delete("/{kind}/{slug}", status_code=204)
async def delete_file(
    kind: str,
    slug: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_kind(kind)
    try:
        removed = _delete(kind, slug, db=db)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not removed:
        raise HTTPException(status_code=404, detail=f"{kind}/{slug} not found")
    return None
