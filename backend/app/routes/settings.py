"""Settings routes — API keys, permissions, model defaults, and reset-to-starters."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional

from app.lib.config_manager import config_manager, mask_secret, SECRET_KEYS
from app.lib.files.seed import seed_all
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()


class UpdateSettingsRequest(BaseModel):
    anthropic_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    google_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    tavily_api_key: Optional[str] = None
    exa_api_key: Optional[str] = None
    fred_api_key: Optional[str] = None
    kalshi_api_key_id: Optional[str] = None
    kalshi_private_key_pem: Optional[str] = None
    default_model: Optional[str] = None
    refresh_interval_minutes: Optional[int] = None
    market_hours_only: Optional[bool] = None


class PermissionsRequest(BaseModel):
    allow: list[str] = Field(default_factory=list)
    deny: list[str] = Field(default_factory=list)


def _mask_config(config: dict) -> dict:
    """Return a copy of *config* with secret values masked."""
    return {
        key: (mask_secret(value) if key in SECRET_KEYS else value)
        for key, value in config.items()
    }


@router.get("")
async def get_settings():
    """Return current settings with secret keys masked."""
    return _mask_config(config_manager.get_all())


@router.put("")
async def update_settings(req: UpdateSettingsRequest):
    """Update settings and save to config.json."""
    updates = req.model_dump(exclude_none=True)
    return _mask_config(config_manager.update(updates))


@router.get("/models")
async def get_available_models():
    """Return all supported LLM models (without internal config_key detail)."""
    from app.lib.agent.models import MODEL_REGISTRY

    return [
        {"id": m["id"], "display_name": m["display_name"], "provider": m["provider"]}
        for m in MODEL_REGISTRY
    ]


@router.get("/status")
async def get_settings_status():
    """Check config status for first-run detection."""
    return {
        "config_exists": config_manager.config_exists(),
        "missing_keys": config_manager.get_missing_keys(),
    }


# ---------------------------------------------------------------------------
# Permissions sub-resource
# ---------------------------------------------------------------------------


@router.get("/permissions")
async def get_permissions(current_user: User = Depends(get_current_user)):
    """Return the current per-tool permission overrides as ``{allow, deny}``."""
    perms = config_manager.get("permissions", {}) or {}
    return {
        "allow": list(perms.get("allow", []) or []),
        "deny": list(perms.get("deny", []) or []),
    }


@router.put("/permissions")
async def update_permissions(
    req: PermissionsRequest,
    current_user: User = Depends(get_current_user),
):
    """Replace the permission allow/deny pattern lists in config.json."""
    new_perms = {"allow": list(req.allow), "deny": list(req.deny)}
    config_manager.update({"permissions": new_perms})
    return new_perms


# ---------------------------------------------------------------------------
# Reset to starters
# ---------------------------------------------------------------------------


@router.post("/reset-starters")
async def reset_to_starters(current_user: User = Depends(get_current_user)):
    """Re-seed missing starter files from ``backend/data/starter_*``.

    Existing user-edited files are preserved — the seeder only writes when
    the target slug is absent. Useful for restoring a deleted starter without
    wiping the rest of the library.
    """
    try:
        summary = seed_all()
    except Exception as exc:  # pragma: no cover — defensive guard
        raise HTTPException(status_code=500, detail=f"reset failed: {exc}")
    return {"restored": summary}
