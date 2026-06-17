"""Batch resolution endpoint for artifact data bindings.

Frontend surfaces (Research tab, View page) collect the bindings inside an
artifact and resolve them in one round trip. Results are index-aligned with
the request; invalid bindings come back as per-slot error envelopes rather
than failing the batch. A future pinned-artifact scheduler calls the same
``resolve_bindings`` seam directly.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib.bindings import resolve_bindings
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)

_MAX_BATCH = 50


class ResolveRequest(BaseModel):
    bindings: list[Any] = Field(..., max_length=_MAX_BATCH)


@router.post("/resolve")
async def resolve(
    payload: ResolveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    results = await resolve_bindings(payload.bindings)
    return {"results": results}
