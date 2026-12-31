"""MCP server loader (``~/.nirvana/mcp-servers/<slug>.json``).

Built-in MCP (in-process):

    {
      "name": "yfinance",
      "description": "...",
      "transport": "in-process",
      "module": "app.lib.mcp.builtins.yfinance",
      "is_builtin": true,
      "enabled": true
    }

User stdio MCP:

    {
      "name": "filesystem-mcp",
      "description": "...",
      "transport": "stdio",
      "command": "uvx",
      "args": ["mcp-server-filesystem", "/Users/me/Documents"],
      "env": {},
      "is_builtin": false,
      "enabled": true
    }
"""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.lib.files.base import (
    FrontmatterError,
    SlugError,
    dir_fingerprint,
    invalidate_caches,
    kind_root,
    register_cache_invalidator,
    slug_path,
    validate_slug,
)

logger = logging.getLogger(__name__)

_KIND = "mcp-servers"
_TRANSPORTS = ("in-process", "stdio", "http")


@dataclass(frozen=True)
class MCPServer:
    slug: str
    name: str
    description: str
    transport: str
    is_builtin: bool
    enabled: bool
    # in-process
    module: str | None
    # stdio
    command: str | None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    # http
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    oauth: dict[str, Any] | None = None
    timeout_seconds: float | None = None
    path: Path | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "transport": self.transport,
            "is_builtin": self.is_builtin,
            "enabled": self.enabled,
        }
        if self.transport == "in-process":
            d["module"] = self.module
        elif self.transport == "http":
            d["url"] = self.url
            d["headers"] = dict(self.headers)
            if self.oauth:
                d["oauth"] = dict(self.oauth)
        else:
            d["command"] = self.command
            d["args"] = list(self.args)
            d["env"] = dict(self.env)
        if self.timeout_seconds is not None:
            d["timeout_seconds"] = self.timeout_seconds
        return d


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache_lock = threading.RLock()
_cache: dict[str, MCPServer] = {}
_cache_loaded = False
_cache_fingerprint: tuple[float, int] = (0.0, 0)


def _validate_payload(slug: str, data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise FrontmatterError(f"mcp '{slug}' must be a JSON object")
    name = data.get("name")
    description = data.get("description")
    transport = data.get("transport")
    if not isinstance(name, str) or not name:
        raise FrontmatterError(f"mcp '{slug}' missing 'name'")
    if not isinstance(description, str):
        raise FrontmatterError(f"mcp '{slug}' missing 'description'")
    if transport not in _TRANSPORTS:
        raise FrontmatterError(
            f"mcp '{slug}' transport must be one of {_TRANSPORTS}, got {transport!r}"
        )

    if transport == "in-process":
        module = data.get("module")
        if not isinstance(module, str) or not module:
            raise FrontmatterError(f"mcp '{slug}' (in-process) missing 'module'")
    elif transport == "http":
        from urllib.parse import urlparse

        url = data.get("url")
        if not isinstance(url, str) or not url.strip():
            raise FrontmatterError(f"mcp '{slug}' (http) missing 'url'")
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise FrontmatterError(
                f"mcp '{slug}' (http) 'url' must be a valid http(s) URL"
            )
        headers = data.get("headers", {})
        if not isinstance(headers, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in headers.items()
        ):
            raise FrontmatterError(f"mcp '{slug}' (http) 'headers' must be str->str")
        oauth = data.get("oauth")
        if oauth is not None:
            if not isinstance(oauth, dict):
                raise FrontmatterError(f"mcp '{slug}' (http) 'oauth' must be an object")
            for str_key in ("client_id", "client_secret", "authorization_server"):
                val = oauth.get(str_key)
                if val is not None and not isinstance(val, str):
                    raise FrontmatterError(
                        f"mcp '{slug}' (http) 'oauth.{str_key}' must be a string"
                    )
            scopes = oauth.get("scopes")
            if scopes is not None and not (
                isinstance(scopes, str)
                or (
                    isinstance(scopes, list)
                    and all(isinstance(s, str) for s in scopes)
                )
            ):
                raise FrontmatterError(
                    f"mcp '{slug}' (http) 'oauth.scopes' must be a string or list of strings"
                )
    else:
        command = data.get("command")
        if not isinstance(command, str) or not command:
            raise FrontmatterError(f"mcp '{slug}' (stdio) missing 'command'")
        args = data.get("args", [])
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise FrontmatterError(f"mcp '{slug}' (stdio) 'args' must be list of strings")
        env = data.get("env", {})
        if not isinstance(env, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in env.items()
        ):
            raise FrontmatterError(f"mcp '{slug}' (stdio) 'env' must be str->str")
    timeout = data.get("timeout_seconds")
    if timeout is not None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise FrontmatterError(
                f"mcp '{slug}' 'timeout_seconds' must be a positive number"
            )
    return data


def _build(slug: str, path: Path, data: dict[str, Any]) -> MCPServer:
    transport = data["transport"]
    return MCPServer(
        slug=slug,
        name=str(data["name"]),
        description=str(data["description"]),
        transport=transport,
        is_builtin=bool(data.get("is_builtin", False)),
        enabled=bool(data.get("enabled", True)),
        module=data.get("module") if transport == "in-process" else None,
        command=data.get("command") if transport == "stdio" else None,
        args=list(data.get("args", []) or []),
        env=dict(data.get("env", {}) or {}),
        url=str(data["url"]).strip() if transport == "http" and data.get("url") else None,
        headers=dict(data.get("headers", {}) or {}) if transport == "http" else {},
        oauth=dict(data["oauth"]) if transport == "http" and isinstance(data.get("oauth"), dict) else None,
        timeout_seconds=float(data["timeout_seconds"]) if data.get("timeout_seconds") is not None else None,
        path=path,
        raw=dict(data),
    )


def _scan_disk() -> dict[str, MCPServer]:
    root = kind_root(_KIND)
    found: dict[str, MCPServer] = {}
    for entry in root.iterdir():
        if not entry.is_file() or entry.suffix != ".json":
            continue
        slug = entry.stem
        try:
            validate_slug(slug)
        except SlugError:
            logger.warning("skipping mcp file with invalid slug: %s", entry.name)
            continue
        try:
            data = json.loads(entry.read_text())
            _validate_payload(slug, data)
        except (json.JSONDecodeError, FrontmatterError) as exc:
            logger.warning("skipping malformed mcp '%s': %s", slug, exc)
            continue
        found[slug] = _build(slug, entry, data)
    return found


def _ensure_loaded() -> None:
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        current = dir_fingerprint(kind_root(_KIND))
        if _cache_loaded and current == _cache_fingerprint:
            return
        _cache.clear()
        _cache.update(_scan_disk())
        _cache_fingerprint = current
        _cache_loaded = True


def _invalidate(_slug: str | None) -> None:
    global _cache_loaded, _cache_fingerprint
    with _cache_lock:
        _cache.clear()
        _cache_loaded = False
        _cache_fingerprint = (0.0, 0)


register_cache_invalidator(_KIND, _invalidate)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def list_servers(*, enabled_only: bool = False) -> list[MCPServer]:
    _ensure_loaded()
    with _cache_lock:
        servers = list(_cache.values())
    if enabled_only:
        servers = [s for s in servers if s.enabled]
    return sorted(servers, key=lambda s: s.name.lower())


def get_server(slug: str) -> MCPServer | None:
    validate_slug(slug)
    _ensure_loaded()
    with _cache_lock:
        return _cache.get(slug)


def load_strict(slug: str) -> MCPServer:
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"mcp '{slug}' not found at {path}")
    data = json.loads(path.read_text())
    _validate_payload(slug, data)
    return _build(slug, path, data)


def save_server(slug: str, data: dict[str, Any]) -> MCPServer:
    validate_slug(slug)
    _validate_payload(slug, data)
    path = slug_path(_KIND, slug)
    path.write_text(json.dumps(data, indent=2, sort_keys=False))
    invalidate_caches(_KIND, slug)
    return _build(slug, path, data)


def save_server_text(slug: str, text: str) -> MCPServer:
    """Write raw editor JSON verbatim after validating shape."""
    validate_slug(slug)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FrontmatterError(f"mcp '{slug}' invalid JSON: {exc}") from exc
    _validate_payload(slug, data)
    path = slug_path(_KIND, slug)
    path.write_text(text)
    invalidate_caches(_KIND, slug)
    return _build(slug, path, data)


def read_text(slug: str) -> str:
    path = slug_path(_KIND, slug)
    if not path.exists():
        raise FileNotFoundError(f"mcp '{slug}' not found at {path}")
    return path.read_text()


def delete_server(slug: str) -> bool:
    path = slug_path(_KIND, slug)
    if not path.exists():
        return False
    path.unlink()
    invalidate_caches(_KIND, slug)
    return True
