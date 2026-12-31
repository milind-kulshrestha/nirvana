"""OAuth 2.1 + PKCE + Dynamic Client Registration for HTTP MCP servers.

Implements the MCP Authorization specification (2025-03-26 / 2025-06-18):
  - RFC 9728 Protected Resource Metadata discovery (``WWW-Authenticate`` header
    ``resource_metadata`` parameter, path-scoped well-known, and root well-known)
  - RFC 8414 Authorization Server Metadata + OpenID Connect discovery fallback
  - RFC 7591 Dynamic Client Registration (DCR) with optional pre-registered
    ``client_id`` / ``client_secret`` override in the server config
  - OAuth 2.1 Authorization Code flow with PKCE (S256) and RFC 8707 ``resource``
  - Per-slug on-disk token storage under ``~/.nirvana/mcp-oauth/<slug>.json``
    (chmod 0600 on POSIX) with serialized automatic refresh on expiry or 401.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx

from app.lib.files import base as files_base

logger = logging.getLogger(__name__)

_OAUTH_DIR_NAME = "mcp-oauth"
_PENDING_TTL_SECONDS = 600.0  # 10 minutes to complete browser sign-in
_EXPIRY_SKEW_SECONDS = 60.0   # refresh tokens 60s before expiry
_DEFAULT_TIMEOUT_SECONDS = 15.0
_CLIENT_NAME = "Nirvana"

# Match key="value" or key=token pairs inside a WWW-Authenticate header.
_WWW_AUTH_PARAM_RE = re.compile(r'([a-zA-Z0-9_-]+)\s*=\s*(?:"([^"]*)"|([^\s,]+))')


class McpAuthRequiredError(RuntimeError):
    """Raised when an HTTP MCP server requires OAuth sign-in or re-authorization."""

    def __init__(
        self,
        message: str,
        *,
        slug: str,
        server_url: str,
        www_authenticate: str | None = None,
    ):
        super().__init__(message)
        self.slug = slug
        self.server_url = server_url
        self.www_authenticate = www_authenticate


@dataclass
class PendingAuthSession:
    state: str
    slug: str
    server_url: str
    resource: str | None
    redirect_uri: str
    code_verifier: str
    authorization_server: str
    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str | None
    revocation_endpoint: str | None
    client_id: str
    client_secret: str | None
    scope: str | None
    created_at: float


# In-memory store for in-flight PKCE authorization sessions.
_pending_lock = threading.RLock()
_pending_sessions: dict[str, PendingAuthSession] = {}

# Per-slug async refresh locks so concurrent tool calls don't race-refresh.
_refresh_locks_guard = threading.Lock()
_refresh_locks: dict[str, asyncio.Lock] = {}


def _get_refresh_lock(slug: str) -> asyncio.Lock:
    with _refresh_locks_guard:
        lock = _refresh_locks.get(slug)
        if lock is None:
            lock = asyncio.Lock()
            _refresh_locks[slug] = lock
        return lock


# ---------------------------------------------------------------------------
# Token & client registration persistence (~/.nirvana/mcp-oauth/<slug>.json)
# ---------------------------------------------------------------------------


def _oauth_root() -> Path:
    root = files_base.NIRVANA_ROOT / _OAUTH_DIR_NAME
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


def _oauth_path(slug: str) -> Path:
    files_base.validate_slug(slug)
    return _oauth_root() / f"{slug}.json"


def load_oauth_state(slug: str) -> dict[str, Any] | None:
    """Load persisted OAuth state for ``slug``, or ``None`` if absent/invalid."""
    try:
        path = _oauth_path(slug)
    except files_base.SlugError:
        return None
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("mcp-oauth: failed to read state for '%s'", slug)
        return None
    return data if isinstance(data, dict) else None


def save_oauth_state(slug: str, state: dict[str, Any]) -> None:
    """Atomically write OAuth state for ``slug`` with owner-only permissions."""
    path = _oauth_path(slug)
    payload = dict(state)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def delete_oauth_state(slug: str) -> bool:
    """Remove persisted OAuth tokens & client registration for ``slug``."""
    try:
        path = _oauth_path(slug)
    except files_base.SlugError:
        return False
    # Also purge any pending auth sessions for this slug.
    with _pending_lock:
        for st_key in [k for k, v in _pending_sessions.items() if v.slug == slug]:
            _pending_sessions.pop(st_key, None)
    if not path.is_file():
        return False
    try:
        path.unlink()
        return True
    except OSError:
        return False


def get_oauth_status(slug: str, server_url: str | None = None) -> dict[str, Any]:
    """Return a non-sensitive OAuth status summary for UI & API responses."""
    state = load_oauth_state(slug)
    if not state or not state.get("access_token"):
        return {
            "connected": False,
            "expired": False,
            "has_refresh_token": False,
            "expires_at": None,
            "scope": None,
            "authorization_server": None,
            "url_mismatch": False,
        }

    stored_url = state.get("server_url")
    url_mismatch = bool(server_url and stored_url and stored_url != server_url)
    expires_at = state.get("expires_at")
    now = time.time()
    expired = bool(isinstance(expires_at, (int, float)) and now >= expires_at)
    has_refresh = bool(state.get("refresh_token"))
    return {
        "connected": not url_mismatch and (not expired or has_refresh),
        "expired": expired,
        "has_refresh_token": has_refresh,
        "expires_at": expires_at,
        "scope": state.get("scope"),
        "authorization_server": state.get("authorization_server"),
        "url_mismatch": url_mismatch,
    }


# ---------------------------------------------------------------------------
# Header parsing & PKCE helpers
# ---------------------------------------------------------------------------


def parse_www_authenticate(header: str | None) -> dict[str, str]:
    """Parse ``WWW-Authenticate`` parameters (e.g. ``resource_metadata``, ``scope``)."""
    if not header:
        return {}
    out: dict[str, str] = {}
    for match in _WWW_AUTH_PARAM_RE.finditer(header):
        key = match.group(1).lower()
        val = match.group(2) if match.group(2) is not None else match.group(3)
        if val is not None:
            out[key] = val
    return out


def generate_pkce_pair() -> tuple[str, str]:
    """Generate a RFC 7636 PKCE ``(code_verifier, code_challenge)`` pair using S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _origin_of(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid http(s) URL: {url!r}")
    return f"{parsed.scheme}://{parsed.netloc}"


def _is_valid_http_url(url: Any) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


# ---------------------------------------------------------------------------
# Metadata Discovery (RFC 9728 PRM + RFC 8414 AS Metadata / OIDC)
# ---------------------------------------------------------------------------


async def _fetch_json(client: httpx.AsyncClient, url: str) -> dict[str, Any] | None:
    try:
        resp = await client.get(url, headers={"Accept": "application/json"})
    except httpx.HTTPError:
        return None
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


async def discover_oauth_metadata(
    server_url: str,
    *,
    www_authenticate: str | None = None,
    authorization_server_override: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Discover OAuth 2.1 endpoints for ``server_url``.

    Returns a dict with:
      - ``authorization_server``
      - ``authorization_endpoint``
      - ``token_endpoint``
      - ``registration_endpoint`` (optional)
      - ``revocation_endpoint`` (optional)
      - ``resource`` (optional RFC 8707 resource identifier)
      - ``scopes_supported`` (list[str])
      - ``www_scope`` (str | None, if advertised in WWW-Authenticate)
      - ``token_endpoint_auth_methods_supported`` (list[str])
    """
    parsed_srv = urlparse(server_url)
    origin = _origin_of(server_url)
    srv_path = parsed_srv.path.rstrip("/")

    async with httpx.AsyncClient(
        timeout=timeout, transport=transport, follow_redirects=True
    ) as client:
        # 1. If no WWW-Authenticate header was supplied, probe the MCP URL once
        #    so servers that advertise resource_metadata/scope via 401 work seamlessly.
        auth_params = parse_www_authenticate(www_authenticate)
        if not auth_params and not authorization_server_override:
            try:
                probe = await client.post(
                    server_url,
                    headers={
                        "Accept": "application/json, text/event-stream",
                        "Content-Type": "application/json",
                    },
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2025-03-26",
                            "capabilities": {},
                            "clientInfo": {"name": _CLIENT_NAME, "version": "1.0.0"},
                        },
                    },
                )
                if probe.status_code == 401:
                    auth_params = parse_www_authenticate(
                        probe.headers.get("www-authenticate")
                    )
            except httpx.HTTPError:
                pass

        # 2. Protected Resource Metadata (RFC 9728)
        prm: dict[str, Any] | None = None
        prm_candidates: list[str] = []
        if auth_params.get("resource_metadata") and _is_valid_http_url(
            auth_params["resource_metadata"]
        ):
            prm_candidates.append(auth_params["resource_metadata"])
        if srv_path:
            prm_candidates.append(
                f"{origin}/.well-known/oauth-protected-resource{srv_path}"
            )
        prm_candidates.append(f"{origin}/.well-known/oauth-protected-resource")

        seen_urls: set[str] = set()
        for url in prm_candidates:
            if url in seen_urls:
                continue
            seen_urls.add(url)
            data = await _fetch_json(client, url)
            if data and isinstance(data.get("authorization_servers"), list) and data["authorization_servers"]:
                prm = data
                break

        resource: str | None = None
        issuer = authorization_server_override
        prm_scopes: list[str] = []
        if prm:
            if not issuer:
                issuer = str(prm["authorization_servers"][0]).strip()
            if _is_valid_http_url(prm.get("resource")):
                resource = str(prm["resource"]).strip()
            else:
                resource = server_url
            if isinstance(prm.get("scopes_supported"), list):
                prm_scopes = [str(s) for s in prm["scopes_supported"] if s]

        if not issuer:
            issuer = origin

        # 3. Authorization Server Metadata (RFC 8414 + OIDC Discovery)
        issuer_origin = _origin_of(issuer)
        issuer_path = urlparse(issuer).path.rstrip("/")
        as_candidates: list[str] = []
        if issuer_path:
            as_candidates.extend(
                [
                    f"{issuer_origin}/.well-known/oauth-authorization-server{issuer_path}",
                    f"{issuer_origin}/.well-known/openid-configuration{issuer_path}",
                    f"{issuer_origin}{issuer_path}/.well-known/openid-configuration",
                ]
            )
        as_candidates.extend(
            [
                f"{issuer_origin}/.well-known/oauth-authorization-server",
                f"{issuer_origin}/.well-known/openid-configuration",
            ]
        )

        as_meta: dict[str, Any] | None = None
        seen_as: set[str] = set()
        for url in as_candidates:
            if url in seen_as:
                continue
            seen_as.add(url)
            data = await _fetch_json(client, url)
            if (
                data
                and _is_valid_http_url(data.get("authorization_endpoint"))
                and _is_valid_http_url(data.get("token_endpoint"))
            ):
                as_meta = data
                break

        if as_meta is None:
            # MCP 2025-03-26 §2.3.3 default endpoint fallback when AS metadata is absent.
            as_meta = {
                "issuer": issuer,
                "authorization_endpoint": f"{issuer_origin}/authorize",
                "token_endpoint": f"{issuer_origin}/token",
                "registration_endpoint": f"{issuer_origin}/register",
            }

        as_scopes = (
            [str(s) for s in as_meta.get("scopes_supported", []) if s]
            if isinstance(as_meta.get("scopes_supported"), list)
            else []
        )
        auth_methods = (
            [
                str(m)
                for m in as_meta.get("token_endpoint_auth_methods_supported", [])
                if m
            ]
            if isinstance(as_meta.get("token_endpoint_auth_methods_supported"), list)
            else []
        )

        reg_ep = as_meta.get("registration_endpoint")
        rev_ep = as_meta.get("revocation_endpoint")

        return {
            "authorization_server": str(as_meta.get("issuer") or issuer),
            "authorization_endpoint": str(as_meta["authorization_endpoint"]),
            "token_endpoint": str(as_meta["token_endpoint"]),
            "registration_endpoint": str(reg_ep) if _is_valid_http_url(reg_ep) else None,
            "revocation_endpoint": str(rev_ep) if _is_valid_http_url(rev_ep) else None,
            "resource": resource,
            "scopes_supported": prm_scopes or as_scopes,
            "www_scope": auth_params.get("scope"),
            "token_endpoint_auth_methods_supported": auth_methods,
        }


# ---------------------------------------------------------------------------
# Dynamic Client Registration (RFC 7591)
# ---------------------------------------------------------------------------


async def register_dynamic_client(
    registration_endpoint: str,
    redirect_uri: str,
    *,
    scope: str | None = None,
    auth_methods_supported: list[str] | None = None,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str, str | None]:
    """Register Nirvana as a public PKCE client via RFC 7591 DCR.

    Returns ``(client_id, client_secret)``.
    """
    payload: dict[str, Any] = {
        "client_name": _CLIENT_NAME,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
    }
    if not auth_methods_supported or "none" in auth_methods_supported:
        payload["token_endpoint_auth_method"] = "none"
    if scope:
        payload["scope"] = scope

    async with httpx.AsyncClient(
        timeout=timeout, transport=transport, follow_redirects=True
    ) as client:
        resp = await client.post(
            registration_endpoint,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            json=payload,
        )
        if resp.status_code not in (200, 201):
            detail = resp.text[:300]
            raise RuntimeError(
                f"OAuth dynamic client registration failed (HTTP {resp.status_code}): {detail}"
            )
        data = resp.json()
        if not isinstance(data, dict) or not data.get("client_id"):
            raise RuntimeError(
                "OAuth dynamic client registration response missing 'client_id'"
            )
        client_id = str(data["client_id"])
        client_secret = (
            str(data["client_secret"]) if data.get("client_secret") else None
        )
        return client_id, client_secret


# ---------------------------------------------------------------------------
# Authorization Start & Callback Code Exchange
# ---------------------------------------------------------------------------


def _prune_pending_sessions() -> None:
    now = time.time()
    expired = [
        k
        for k, sess in _pending_sessions.items()
        if now - sess.created_at > _PENDING_TTL_SECONDS
    ]
    for k in expired:
        _pending_sessions.pop(k, None)


def _normalize_scope_config(raw: Any) -> str | None:
    if isinstance(raw, list):
        parts = [str(s).strip() for s in raw if str(s).strip()]
        return " ".join(parts) if parts else None
    if isinstance(raw, str) and raw.strip():
        return " ".join(raw.strip().split())
    return None


async def start_oauth_flow(
    *,
    slug: str,
    server_url: str,
    redirect_uri: str,
    oauth_config: dict[str, Any] | None = None,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Discover endpoints, ensure a client_id (configured, cached, or DCR),
    and return the PKCE authorization URL to open in the user's browser.
    """
    files_base.validate_slug(slug)
    cfg = oauth_config if isinstance(oauth_config, dict) else {}

    meta = await discover_oauth_metadata(
        server_url,
        authorization_server_override=cfg.get("authorization_server"),
        timeout=timeout,
        transport=transport,
    )

    # Choose scope: explicit server config > WWW-Authenticate scope > PRM scopes
    scope = (
        _normalize_scope_config(cfg.get("scopes"))
        or _normalize_scope_config(cfg.get("scope"))
        or _normalize_scope_config(meta.get("www_scope"))
        or _normalize_scope_config(meta.get("scopes_supported"))
    )

    # Resolve client_id: explicit config > cached DCR for same AS+redirect_uri > fresh DCR
    client_id = str(cfg["client_id"]).strip() if cfg.get("client_id") else None
    client_secret = (
        str(cfg["client_secret"]).strip() if cfg.get("client_secret") else None
    )

    if not client_id:
        existing = load_oauth_state(slug)
        if (
            existing
            and existing.get("client_id")
            and existing.get("authorization_server") == meta["authorization_server"]
            and existing.get("redirect_uri") == redirect_uri
        ):
            client_id = str(existing["client_id"])
            client_secret = (
                str(existing["client_secret"]) if existing.get("client_secret") else None
            )

    if not client_id:
        reg_ep = meta.get("registration_endpoint")
        if not reg_ep:
            raise RuntimeError(
                "Authorization server does not advertise a dynamic client "
                "registration endpoint; provide oauth.client_id in the MCP server config."
            )
        client_id, client_secret = await register_dynamic_client(
            reg_ep,
            redirect_uri,
            scope=scope,
            auth_methods_supported=meta.get("token_endpoint_auth_methods_supported"),
            timeout=timeout,
            transport=transport,
        )

    code_verifier, code_challenge = generate_pkce_pair()
    state_token = secrets.token_urlsafe(32)

    params: dict[str, str] = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "state": state_token,
    }
    if scope:
        params["scope"] = scope
    if meta.get("resource"):
        params["resource"] = str(meta["resource"])

    sep = "&" if "?" in meta["authorization_endpoint"] else "?"
    authorization_url = f"{meta['authorization_endpoint']}{sep}{urlencode(params)}"

    pending = PendingAuthSession(
        state=state_token,
        slug=slug,
        server_url=server_url,
        resource=meta.get("resource"),
        redirect_uri=redirect_uri,
        code_verifier=code_verifier,
        authorization_server=meta["authorization_server"],
        authorization_endpoint=meta["authorization_endpoint"],
        token_endpoint=meta["token_endpoint"],
        registration_endpoint=meta.get("registration_endpoint"),
        revocation_endpoint=meta.get("revocation_endpoint"),
        client_id=client_id,
        client_secret=client_secret,
        scope=scope,
        created_at=time.time(),
    )
    with _pending_lock:
        _prune_pending_sessions()
        _pending_sessions[state_token] = pending

    return {
        "slug": slug,
        "authorization_url": authorization_url,
        "state": state_token,
        "redirect_uri": redirect_uri,
        "authorization_server": meta["authorization_server"],
        "scope": scope,
    }


async def complete_oauth_callback(
    *,
    code: str,
    state: str,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Validate ``state`` and exchange the authorization ``code`` for tokens."""
    with _pending_lock:
        _prune_pending_sessions()
        pending = _pending_sessions.pop(state, None)

    if pending is None:
        raise ValueError("Invalid or expired OAuth state parameter. Please try connecting again.")

    form: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": pending.redirect_uri,
        "client_id": pending.client_id,
        "code_verifier": pending.code_verifier,
    }
    if pending.client_secret:
        form["client_secret"] = pending.client_secret
    if pending.resource:
        form["resource"] = pending.resource

    async with httpx.AsyncClient(
        timeout=timeout, transport=transport, follow_redirects=True
    ) as client:
        resp = await client.post(
            pending.token_endpoint,
            headers={"Accept": "application/json"},
            data=form,
        )
        if resp.status_code != 200:
            detail = resp.text[:300]
            raise RuntimeError(
                f"OAuth token exchange failed (HTTP {resp.status_code}): {detail}"
            )
        token_data = resp.json()

    if not isinstance(token_data, dict) or not token_data.get("access_token"):
        raise RuntimeError("OAuth token response missing 'access_token'")

    expires_in = token_data.get("expires_in")
    expires_at: float | None = None
    if isinstance(expires_in, (int, float)) and expires_in > 0:
        expires_at = time.time() + float(expires_in)

    stored = {
        "slug": pending.slug,
        "server_url": pending.server_url,
        "resource": pending.resource,
        "redirect_uri": pending.redirect_uri,
        "authorization_server": pending.authorization_server,
        "authorization_endpoint": pending.authorization_endpoint,
        "token_endpoint": pending.token_endpoint,
        "registration_endpoint": pending.registration_endpoint,
        "revocation_endpoint": pending.revocation_endpoint,
        "client_id": pending.client_id,
        "client_secret": pending.client_secret,
        "access_token": str(token_data["access_token"]),
        "refresh_token": (
            str(token_data["refresh_token"])
            if token_data.get("refresh_token")
            else None
        ),
        "token_type": str(token_data.get("token_type") or "Bearer"),
        "scope": str(token_data.get("scope") or pending.scope or "") or None,
        "expires_at": expires_at,
    }
    save_oauth_state(pending.slug, stored)
    return {
        "slug": pending.slug,
        "authorization_server": pending.authorization_server,
        "scope": stored["scope"],
        "expires_at": expires_at,
    }


# ---------------------------------------------------------------------------
# Runtime Token Retrieval, Automatic Refresh, and Disconnect/Revocation
# ---------------------------------------------------------------------------


async def refresh_access_token(
    slug: str,
    *,
    server_url: str,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str | None:
    """Refresh the stored OAuth access token for ``slug`` if a refresh token exists.

    Serialized per slug so concurrent tool calls don't trigger duplicate refreshes.
    Returns the new access token, or ``None`` if refresh is unavailable/fails.
    """
    lock = _get_refresh_lock(slug)
    async with lock:
        state = load_oauth_state(slug)
        if not state:
            return None
        if state.get("server_url") and state["server_url"] != server_url:
            return None
        refresh_token = state.get("refresh_token")
        token_endpoint = state.get("token_endpoint")
        client_id = state.get("client_id")
        if not refresh_token or not token_endpoint or not client_id:
            return None

        form: dict[str, str] = {
            "grant_type": "refresh_token",
            "refresh_token": str(refresh_token),
            "client_id": str(client_id),
        }
        if state.get("client_secret"):
            form["client_secret"] = str(state["client_secret"])
        if state.get("resource"):
            form["resource"] = str(state["resource"])

        try:
            async with httpx.AsyncClient(
                timeout=timeout, transport=transport, follow_redirects=True
            ) as client:
                resp = await client.post(
                    str(token_endpoint),
                    headers={"Accept": "application/json"},
                    data=form,
                )
            if resp.status_code != 200:
                logger.warning(
                    "mcp-oauth: refresh failed for '%s' (HTTP %s)",
                    slug,
                    resp.status_code,
                )
                return None
            token_data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("mcp-oauth: refresh error for '%s': %s", slug, exc)
            return None

        if not isinstance(token_data, dict) or not token_data.get("access_token"):
            return None

        expires_in = token_data.get("expires_in")
        expires_at: float | None = None
        if isinstance(expires_in, (int, float)) and expires_in > 0:
            expires_at = time.time() + float(expires_in)

        updated = dict(state)
        updated["access_token"] = str(token_data["access_token"])
        if token_data.get("refresh_token"):
            updated["refresh_token"] = str(token_data["refresh_token"])
        if token_data.get("token_type"):
            updated["token_type"] = str(token_data["token_type"])
        if token_data.get("scope"):
            updated["scope"] = str(token_data["scope"])
        updated["expires_at"] = expires_at
        save_oauth_state(slug, updated)
        return updated["access_token"]


async def get_valid_access_token(
    slug: str,
    *,
    server_url: str,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str | None:
    """Return a valid Bearer token for ``slug``, refreshing automatically if expired."""
    state = load_oauth_state(slug)
    if not state or not state.get("access_token"):
        return None
    if state.get("server_url") and state["server_url"] != server_url:
        return None

    expires_at = state.get("expires_at")
    if isinstance(expires_at, (int, float)) and time.time() >= (
        expires_at - _EXPIRY_SKEW_SECONDS
    ):
        refreshed = await refresh_access_token(
            slug, server_url=server_url, timeout=timeout, transport=transport
        )
        if refreshed:
            return refreshed
        # If expired and refresh failed, don't send a known-dead token unless not yet past expiry
        if time.time() >= expires_at:
            return None

    return str(state["access_token"])


async def disconnect_oauth(
    slug: str,
    *,
    timeout: float = 10.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Best-effort revoke tokens at the AS (if supported) and delete local state."""
    state = load_oauth_state(slug)
    if state and _is_valid_http_url(state.get("revocation_endpoint")):
        token = state.get("refresh_token") or state.get("access_token")
        if token:
            form: dict[str, str] = {"token": str(token)}
            if state.get("client_id"):
                form["client_id"] = str(state["client_id"])
            if state.get("client_secret"):
                form["client_secret"] = str(state["client_secret"])
            try:
                async with httpx.AsyncClient(
                    timeout=timeout, transport=transport, follow_redirects=True
                ) as client:
                    await client.post(str(state["revocation_endpoint"]), data=form)
            except httpx.HTTPError:
                logger.debug("mcp-oauth: revocation request failed for '%s'", slug)
    return delete_oauth_state(slug)
