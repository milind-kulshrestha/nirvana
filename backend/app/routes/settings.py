"""Settings routes — API keys, permissions, model defaults, and reset-to-starters."""

import html
import json as _json
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from typing import Optional

from app.lib.config_manager import config_manager, mask_secret, SECRET_KEYS
from app.lib.files.seed import seed_all
from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()


class UpdateSettingsRequest(BaseModel):
    openrouter_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    google_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    tavily_api_key: Optional[str] = None
    exa_api_key: Optional[str] = None
    fred_api_key: Optional[str] = None
    zai_api_key: Optional[str] = None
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
    from app.lib.agent.models import get_model_registry

    return [
        {"id": m["id"], "display_name": m["display_name"], "provider": m["provider"]}
        for m in get_model_registry()
    ]


@router.get("/schedule-options")
async def get_schedule_options():
    """Option sets for the workflow schedule editor (typed union, issue #176).

    Single-sourced from ``app.lib.files.views`` so the frontend picker can't
    drift from what the validator accepts.
    """
    from app.lib.files import views

    return {
        "types": list(views.SCHEDULE_TYPES),
        "freqs": list(views.SCHEDULE_FREQS),
        "days_of_week": list(views.SCHEDULE_DAYS_OF_WEEK),
        "day_of_month": {
            "min": 1,
            "max": views.SCHEDULE_DAY_OF_MONTH_MAX,
            "special": [views.SCHEDULE_DAY_OF_MONTH_LAST],
        },
        "event_types": list(views.SCHEDULE_EVENT_TYPES),
        "event_offsets": list(views.SCHEDULE_EVENT_OFFSETS),
    }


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
async def reset_to_starters(
    overwrite: bool = False,
    current_user: User = Depends(get_current_user),
):
    """Re-seed starter files from ``backend/data/starter_*``.

    By default existing user-edited files are preserved — the seeder only writes
    when the target slug is absent. Pass ``overwrite=true`` to refresh existing
    starter slugs to the latest bundled templates.
    """
    try:
        summary = seed_all(include_deleted=True, overwrite=overwrite)
    except Exception as exc:  # pragma: no cover — defensive guard
        raise HTTPException(status_code=500, detail=f"reset failed: {exc}")
    return {"restored": summary}


# ---------------------------------------------------------------------------
# MCP server connection test, tool discovery & OAuth 2.1 (Epic H5 / #205)
# ---------------------------------------------------------------------------


class McpOAuthStartRequest(BaseModel):
    redirect_uri: Optional[str] = None


def _render_oauth_callback_html(
    *,
    ok: bool,
    title: str,
    detail: str,
    slug: str | None = None,
) -> str:
    safe_title = html.escape(title)
    safe_detail = html.escape(detail)
    payload_json = (
        _json.dumps(
            {
                "type": "nirvana-mcp-oauth-complete",
                "ok": ok,
                "slug": slug,
                "error": None if ok else detail,
            }
        )
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    accent = "#10b981" if ok else "#ef4444"
    badge = "Connected" if ok else "Connection Failed"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Nirvana — {safe_title}</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #0b0e14; color: #e5e7eb;
      display: flex; align-items: center; justify-content: center;
      min-height: 100vh; margin: 0; padding: 24px;
    }}
    .card {{
      max-width: 440px; width: 100%; background: #131722;
      border: 1px solid #262c3a; border-radius: 14px; padding: 28px;
      box-shadow: 0 12px 32px rgba(0,0,0,0.45);
    }}
    .badge {{
      display: inline-block; font-size: 11px; font-weight: 600;
      text-transform: uppercase; letter-spacing: 0.08em;
      color: {accent}; background: {accent}1f; border: 1px solid {accent}44;
      padding: 4px 10px; border-radius: 999px; margin-bottom: 14px;
    }}
    h1 {{ font-size: 18px; margin: 0 0 8px; color: #f9fafb; }}
    p {{ font-size: 13px; line-height: 1.5; color: #9ca3af; margin: 0 0 18px; }}
    .hint {{ font-size: 12px; color: #6b7280; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">{badge}</div>
    <h1>{safe_title}</h1>
    <p>{safe_detail}</p>
    <p class="hint">You can close this browser tab and return to Nirvana.</p>
  </div>
  <script>
    try {{
      if (window.opener && !window.opener.closed) {{
        window.opener.postMessage({payload_json}, "*");
      }}
    }} catch (e) {{}}
  </script>
</body>
</html>"""


@router.get("/mcp-servers/oauth-status")
async def get_mcp_oauth_statuses(
    current_user: User = Depends(get_current_user),
):
    """Return non-sensitive OAuth connection status for all HTTP MCP servers."""
    from app.lib.files import mcp_servers as mcp_files
    from app.lib.mcp.oauth import get_oauth_status

    statuses = {}
    for srv in mcp_files.list_servers():
        if srv.transport == "http":
            statuses[srv.slug] = get_oauth_status(srv.slug, server_url=srv.url)
    return statuses


@router.get("/mcp-servers/oauth/callback", response_class=HTMLResponse)
async def mcp_oauth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
):
    """OAuth 2.1 redirect callback for remote HTTP MCP servers.

    Publicly reachable from the user's system browser (including Tauri desktop)
    and authenticated by the single-use cryptographic ``state`` + PKCE verifier.
    """
    from app.lib.mcp.oauth import complete_oauth_callback

    if error:
        desc = error_description or error
        return HTMLResponse(
            content=_render_oauth_callback_html(
                ok=False,
                title="Authorization Denied",
                detail=f"The authorization server returned an error: {desc}",
            ),
            status_code=400,
        )

    if not code or not state:
        return HTMLResponse(
            content=_render_oauth_callback_html(
                ok=False,
                title="Missing OAuth Parameters",
                detail="Callback did not include both 'code' and 'state'. Please start the connection again from Nirvana.",
            ),
            status_code=400,
        )

    try:
        result = await complete_oauth_callback(code=code, state=state)
    except ValueError as exc:
        return HTMLResponse(
            content=_render_oauth_callback_html(
                ok=False,
                title="Authorization Expired",
                detail=str(exc),
            ),
            status_code=400,
        )
    except Exception as exc:  # noqa: BLE001
        return HTMLResponse(
            content=_render_oauth_callback_html(
                ok=False,
                title="Token Exchange Failed",
                detail=str(exc) or exc.__class__.__name__,
            ),
            status_code=502,
        )

    slug = result["slug"]
    return HTMLResponse(
        content=_render_oauth_callback_html(
            ok=True,
            title=f"Connected to {slug}",
            detail="OAuth tokens were saved securely to your local Nirvana profile.",
            slug=slug,
        ),
        status_code=200,
    )


@router.post("/mcp-servers/{slug}/oauth/start")
async def start_mcp_oauth(
    slug: str,
    request: Request,
    body: Optional[McpOAuthStartRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """Discover OAuth 2.1 metadata, run DCR if needed, and return the sign-in URL."""
    from app.lib.files import mcp_servers as mcp_files
    from app.lib.files.base import SlugError
    from app.lib.mcp.oauth import start_oauth_flow

    try:
        server = mcp_files.get_server(slug)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if server is None:
        raise HTTPException(status_code=404, detail=f"MCP server '{slug}' not found")
    if server.transport != "http" or not server.url:
        raise HTTPException(
            status_code=400,
            detail="OAuth is only supported for HTTP MCP servers.",
        )

    default_redirect = (
        str(request.base_url).rstrip("/")
        + "/api/settings/mcp-servers/oauth/callback"
    )
    redirect_uri = (
        body.redirect_uri.strip()
        if body and body.redirect_uri and body.redirect_uri.strip()
        else default_redirect
    )

    try:
        result = await start_oauth_flow(
            slug=slug,
            server_url=server.url,
            redirect_uri=redirect_uri,
            oauth_config=server.oauth,
            timeout=float(server.timeout_seconds or 15.0),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=str(exc) or exc.__class__.__name__,
        ) from exc

    return result


@router.delete("/mcp-servers/{slug}/oauth")
async def disconnect_mcp_oauth(
    slug: str,
    current_user: User = Depends(get_current_user),
):
    """Revoke (best-effort) and delete saved OAuth tokens for an MCP server."""
    from app.lib.files.base import SlugError, validate_slug
    from app.lib.mcp.oauth import disconnect_oauth

    try:
        validate_slug(slug)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    removed = await disconnect_oauth(slug)
    return {"slug": slug, "disconnected": True, "removed": removed}


@router.post("/mcp-servers/{slug}/test")
async def test_mcp_server(
    slug: str,
    current_user: User = Depends(get_current_user),
):
    """Connect to one configured MCP server and return its discovered tools."""
    import asyncio

    from app.lib.files import mcp_servers as mcp_files
    from app.lib.files.base import SlugError
    from app.lib.mcp import bridge
    from app.lib.mcp.oauth import McpAuthRequiredError

    try:
        server = mcp_files.get_server(slug)
    except SlugError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if server is None:
        raise HTTPException(status_code=404, detail=f"MCP server '{slug}' not found")

    timeout = float(server.timeout_seconds or 15.0)
    try:
        conn = await asyncio.wait_for(bridge._connect_default(server), timeout=timeout)
        specs = await asyncio.wait_for(conn.list_tools(), timeout=timeout)
    except McpAuthRequiredError as exc:
        return {
            "ok": False,
            "slug": slug,
            "tool_count": 0,
            "tools": [],
            "error": str(exc),
            "auth_required": True,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "slug": slug,
            "tool_count": 0,
            "tools": [],
            "error": str(exc) or exc.__class__.__name__,
            "auth_required": False,
        }

    tools = [
        {
            "name": f"mcp__{slug}__{s['name']}",
            "raw_name": s["name"],
            "description": s.get("description") or "",
        }
        for s in specs
        if isinstance(s, dict) and s.get("name")
    ]
    return {
        "ok": True,
        "slug": slug,
        "tool_count": len(tools),
        "tools": tools,
        "error": None,
        "auth_required": False,
    }
