"""Read-only artifact-serving routes (issue #92, epic #89).

Surfaces the files an ``execute_python`` run wrote (its artifact manifest) and
the durable assets attached to a research doc so the canvas can render charts,
tables and reports. Serving is read-only and path-traversal guarded; the bytes
themselves are produced by the agent, so no mutation surface is exposed here.

URL surface::

    GET /api/artifacts/exec/<conv>/<name>        one exec-workspace artifact
    GET /api/artifacts/research/<slug>/<name>     one attached research asset
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.lib.agent.code_execution import resolve_exec_artifact
from app.lib.files.research import resolve_research_asset
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/exec/{conv}/{name}")
def get_exec_artifact(
    conv: str, name: str, user: User = Depends(get_current_user)
) -> FileResponse:
    """Serve one file from a conversation's execute_python workspace."""
    try:
        path = resolve_exec_artifact(conv, name)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid artifact path")
    if path is None:
        raise HTTPException(status_code=404, detail="artifact not found")
    return FileResponse(path, filename=name)


@router.get("/research/{slug}/{name}")
def get_research_asset(
    slug: str, name: str, user: User = Depends(get_current_user)
) -> FileResponse:
    """Serve one durable asset attached to a research doc."""
    try:
        path = resolve_research_asset(slug, name)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid asset path")
    if path is None:
        raise HTTPException(status_code=404, detail="asset not found")
    return FileResponse(path, filename=name)
