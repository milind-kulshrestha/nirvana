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
from app.lib.files import instructions as ci_lib
from app.lib.files import mcp_servers as mcp_lib
from app.lib.files import research as research_lib
from app.lib.files import skills as skills_lib
from app.lib.files import views as views_lib
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


_KINDS = {"agents", "skills", "custom-instructions", "mcp-servers", "research", "views"}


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
            {"slug": s.slug, "name": s.name, "description": s.description}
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
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _write_raw(kind: str, slug: str, text: str) -> None:
    """Persist editor text verbatim; loaders validate frontmatter / JSON shape."""
    if kind == "agents":
        agents_lib.save_agent_text(slug, text)
        return
    if kind == "skills":
        skills_lib.save_skill_text(slug, text)
        return
    if kind == "custom-instructions":
        ci_lib.save_instruction_text(slug, text)
        return
    if kind == "mcp-servers":
        mcp_lib.save_server_text(slug, text)
        return
    if kind == "research":
        research_lib.save_research_text(slug, text)
        return
    if kind == "views":
        views_lib.save_view_text(slug, text)
        return
    raise HTTPException(status_code=404, detail=f"unknown kind {kind!r}")


def _delete(kind: str, slug: str) -> bool:
    if kind == "agents":
        return agents_lib.delete_agent(slug)
    if kind == "skills":
        return skills_lib.delete_skill(slug)
    if kind == "custom-instructions":
        return ci_lib.delete_instruction(slug)
    if kind == "mcp-servers":
        return mcp_lib.delete_server(slug)
    if kind == "research":
        return research_lib.delete_research(slug)
    if kind == "views":
        return views_lib.delete_view(slug)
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
        _write_raw(kind, slug, payload.text)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FrontmatterError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"kind": kind, "slug": slug, "text": payload.text}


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
    if _exists(kind, slug):
        raise HTTPException(status_code=409, detail=f"{kind}/{slug} already exists")
    try:
        _write_raw(kind, slug, payload.text)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FrontmatterError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"kind": kind, "slug": slug, "text": payload.text}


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
        removed = _delete(kind, slug)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not removed:
        raise HTTPException(status_code=404, detail=f"{kind}/{slug} not found")
    return None
