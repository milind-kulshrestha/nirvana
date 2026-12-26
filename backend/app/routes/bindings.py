"""Batch resolution endpoint for artifact data bindings and compute blocks.

Frontend surfaces (Research tab, View page) collect the bindings inside an
artifact and resolve them in one round trip. Results are index-aligned with
the request; invalid bindings come back as per-slot error envelopes rather
than failing the batch.

``POST /api/bindings/compute`` executes saved Tier-A scripts backing live
``compute`` blocks (Epic H4 / #204) with a short TTL cache. Tier-B scripts
(requiring network/process/native capabilities) never auto-run here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib.bindings import resolve_bindings
from app.lib.files.base import FrontmatterError, SlugError, validate_slug
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)

_MAX_BATCH = 50
_COMPUTE_CACHE_TTL_SECONDS = 60.0
_COMPUTE_CACHE: dict[tuple[str, str | None, str], tuple[float, dict[str, Any]]] = {}
_COMPUTE_CACHE_LOCK = threading.Lock()
_STRUCTURED_COMPUTE_KINDS = ("table", "metric_grid", "chart", "markdown")


def clear_compute_cache() -> None:
    """Clear the in-memory compute-block execution cache (tests and manual reset)."""
    with _COMPUTE_CACHE_LOCK:
        _COMPUTE_CACHE.clear()


class ResolveRequest(BaseModel):
    bindings: list[Any] = Field(..., max_length=_MAX_BATCH)


class ComputeRequest(BaseModel):
    script: str
    params: dict[str, Any] | None = None
    refresh: bool = False


def _extract_structured_block(slug: str, stdout: str) -> dict[str, Any] | None:
    """If *stdout* is a valid Nirvana block JSON object, validate and return it."""
    text = (stdout or "").strip()
    if not text or not text.startswith("{"):
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    if parsed.get("kind") not in _STRUCTURED_COMPUTE_KINDS:
        return None
    from app.lib.files.views import _validate_block

    try:
        _validate_block(slug, 0, parsed)
    except FrontmatterError:
        return None
    return parsed


@router.post("/resolve")
async def resolve(
    payload: ResolveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    results = await resolve_bindings(payload.bindings)
    return {"results": results}


@router.post("/compute")
async def run_compute_block(
    payload: ComputeRequest,
    current_user: User = Depends(get_current_user),
):
    """Execute a saved Tier-A script for a view ``compute`` block."""
    from app.lib.agent import scripts as scripts_mod

    try:
        validate_slug(payload.script)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    manifest = scripts_mod.get_script(payload.script)
    if manifest is None:
        raise HTTPException(
            status_code=404, detail=f"Script '{payload.script}' not found"
        )

    # Always re-classify from live source so an edited script can never silently
    # auto-run with elevated capabilities.
    classification = scripts_mod.classify_script(payload.script)
    if classification.tier != "A":
        return {
            "status": "blocked",
            "script": payload.script,
            "tier": classification.tier,
            "capabilities": list(classification.required_capabilities),
            "error": (
                "Tier B scripts require explicit approval and cannot auto-run "
                "in a view."
            ),
            "cached": False,
            "block": None,
        }

    params_key = json.dumps(payload.params or {}, sort_keys=True, default=str)
    cache_key = (payload.script, manifest.updated_at, params_key)
    now_mono = time.monotonic()

    if not payload.refresh:
        with _COMPUTE_CACHE_LOCK:
            hit = _COMPUTE_CACHE.get(cache_key)
            if hit and (now_mono - hit[0]) < _COMPUTE_CACHE_TTL_SECONDS:
                return {**hit[1], "cached": True}

    result = await asyncio.to_thread(
        scripts_mod.run_script, payload.script, params=payload.params
    )

    if result.timed_out or result.exit_code != 0:
        return {
            "status": "error",
            "script": payload.script,
            "tier": classification.tier,
            "capabilities": [],
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "duration_ms": result.duration_ms,
            "block": None,
            "cached": False,
        }

    block = _extract_structured_block(payload.script, result.stdout)
    response: dict[str, Any] = {
        "status": "ok",
        "script": payload.script,
        "tier": classification.tier,
        "capabilities": [],
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.exit_code,
        "timed_out": False,
        "duration_ms": result.duration_ms,
        "block": block,
        "cached": False,
    }
    with _COMPUTE_CACHE_LOCK:
        _COMPUTE_CACHE[cache_key] = (time.monotonic(), response)
    return response
