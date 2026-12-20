"""Alerts REST API — the dashboard's read/write surface (issue #81).

Thin HTTP layer over ``app.lib.alerts.service`` + the evaluator registry. Auth
via ``get_current_user`` only, scoped to the caller's rows — no StateLog /
permission pipeline (those govern agent tools, not direct dashboard actions; the
calendar/ETF routes set the precedent). Condition validation lives in the
service seam, so malformed ``params`` or an unknown ``condition_type`` surface as
422s here.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.lib.alerts.registry import UnknownConditionError, build_alert_registry
from app.lib.alerts.service import (
    AlertNotFoundError,
    create_alert,
    delete_alert,
    list_alerts,
    update_alert,
)
from app.models.alert import Alert
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()
logger = logging.getLogger(__name__)


class AlertCreate(BaseModel):
    symbol: str
    condition_type: str
    params: dict = {}
    repeat: bool = False
    message: str | None = None
    on_trigger: str | None = "notify"
    on_trigger_prompt: str | None = None
    on_trigger_view_slug: str | None = None


class AlertUpdate(BaseModel):
    params: dict | None = None
    message: str | None = None
    repeat: bool | None = None
    rearm: bool = False
    disable: bool = False
    on_trigger: str | None = None
    on_trigger_prompt: str | None = None
    on_trigger_view_slug: str | None = None


def _serialize(alert: Alert) -> dict:
    """Project an Alert row to the API shape the dashboard renders."""
    return {
        "id": alert.id,
        "symbol": alert.symbol,
        "condition_type": alert.condition_type,
        "params": alert.params,
        "repeat": alert.repeat,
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


@router.get("/conditions")
async def conditions(current_user: User = Depends(get_current_user)):
    """Enumerate registered conditions with param schemas for the create dropdown."""
    return {"conditions": build_alert_registry().describe()}


@router.get("")
async def list_(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return the current user's alerts, newest first."""
    rows = list_alerts(db, user_id=current_user.id)
    return {"alerts": [_serialize(r) for r in rows]}


@router.post("", status_code=201)
async def create(
    payload: AlertCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create an alert for the current user. 422 on bad condition/params."""
    try:
        alert = create_alert(
            db,
            user_id=current_user.id,
            symbol=payload.symbol,
            condition_type=payload.condition_type,
            params=payload.params,
            repeat=payload.repeat,
            message=payload.message,
            on_trigger=payload.on_trigger,
            on_trigger_prompt=payload.on_trigger_prompt,
            on_trigger_view_slug=payload.on_trigger_view_slug,
        )
    except (UnknownConditionError, ValueError) as e:
        raise HTTPException(status_code=422, detail=str(e))
    return _serialize(alert)


@router.patch("/{alert_id}")
async def patch(
    alert_id: int,
    payload: AlertUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Edit params/message/repeat and/or re-arm an owned alert.

    Only fields present in the body are touched; absent fields are left as-is.
    404 if the alert is missing or owned by another user, 422 on bad params.
    """
    sent = payload.model_fields_set
    kwargs = {"rearm": payload.rearm, "disable": payload.disable}
    if "params" in sent:
        kwargs["params"] = payload.params
    if "message" in sent:
        kwargs["message"] = payload.message
    if "repeat" in sent:
        kwargs["repeat"] = payload.repeat
    if "on_trigger" in sent:
        kwargs["on_trigger"] = payload.on_trigger
    if "on_trigger_prompt" in sent:
        kwargs["on_trigger_prompt"] = payload.on_trigger_prompt
    if "on_trigger_view_slug" in sent:
        kwargs["on_trigger_view_slug"] = payload.on_trigger_view_slug
    try:
        alert = update_alert(db, user_id=current_user.id, alert_id=alert_id, **kwargs)
    except AlertNotFoundError:
        raise HTTPException(status_code=404, detail="Alert not found")
    except (UnknownConditionError, ValueError) as e:
        raise HTTPException(status_code=422, detail=str(e))
    return _serialize(alert)


@router.delete("/{alert_id}", status_code=204)
async def delete(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete an owned alert. 404 if missing or owned by another user."""
    try:
        delete_alert(db, user_id=current_user.id, alert_id=alert_id)
    except AlertNotFoundError:
        raise HTTPException(status_code=404, detail="Alert not found")
    return Response(status_code=204)
