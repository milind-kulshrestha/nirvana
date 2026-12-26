"""Streamable HTTP MCP transport (Epic H5 / #205).

Connects remote or local HTTP MCP servers (JSON-RPC 2.0 over Streamable HTTP)
via ``httpx.AsyncClient`` and exposes them through the bridge's
``MCPConnection`` protocol (``list_tools`` / ``call_tool``).

Handles both ``application/json`` and ``text/event-stream`` responses,
propagates ``Mcp-Session-Id`` after ``initialize``, and surfaces JSON-RPC /
``isError`` failures cleanly without crashing the turn.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

import httpx

from app.lib.files.mcp_servers import MCPServer

_PROTOCOL_VERSION = "2025-03-26"
_DEFAULT_TIMEOUT_SECONDS = 15.0


def _parse_rpc_response(resp: httpx.Response) -> dict[str, Any]:
    resp.raise_for_status()
    content_type = (resp.headers.get("content-type") or "").lower()
    if "text/event-stream" in content_type:
        last_payload: dict[str, Any] | None = None
        for raw_line in resp.text.splitlines():
            line = raw_line.strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if not body:
                continue
            try:
                parsed = json.loads(body)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and ("result" in parsed or "error" in parsed):
                last_payload = parsed
        if last_payload is None:
            raise RuntimeError("MCP HTTP SSE stream contained no JSON-RPC payload")
        return last_payload
    if not resp.content:
        return {}
    data = resp.json()
    if not isinstance(data, dict):
        raise RuntimeError("MCP HTTP response was not a JSON object")
    return data


def _extract_content_text(result: dict[str, Any]) -> Any:
    content = result.get("content")
    if not isinstance(content, list):
        return result
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("text") is not None:
            parts.append(str(block["text"]))
    return "".join(parts) if parts else result


class HttpMCPConnection:
    """An MCP connection over Streamable HTTP (JSON-RPC 2.0)."""

    def __init__(
        self,
        server: MCPServer,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        if not server.url:
            raise ValueError(f"HTTP MCP '{server.slug}' has no url")
        parsed = urlparse(server.url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"HTTP MCP '{server.slug}' has invalid url: {server.url!r}")
        self._slug = server.slug
        self._url = server.url
        self._headers = dict(server.headers or {})
        self._timeout = float(server.timeout_seconds or _DEFAULT_TIMEOUT_SECONDS)
        self._transport = transport
        self._req_id = 0

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def _base_headers(self, session_id: str | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            **self._headers,
        }
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        return headers

    async def _initialize(self, client: httpx.AsyncClient) -> str | None:
        init_payload = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "nirvana", "version": "1.0.0"},
            },
        }
        resp = await client.post(
            self._url, headers=self._base_headers(), json=init_payload
        )
        data = _parse_rpc_response(resp)
        if "error" in data:
            raise RuntimeError(f"MCP initialize failed: {data['error']}")
        session_id = resp.headers.get("mcp-session-id")
        try:
            await client.post(
                self._url,
                headers=self._base_headers(session_id),
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )
        except Exception:
            pass
        return session_id

    async def _rpc(
        self,
        client: httpx.AsyncClient,
        session_id: str | None,
        method: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        resp = await client.post(
            self._url, headers=self._base_headers(session_id), json=payload
        )
        data = _parse_rpc_response(resp)
        if "error" in data:
            err = data["error"]
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise RuntimeError(msg or f"MCP RPC error on {method}")
        result = data.get("result")
        return result if isinstance(result, dict) else {}

    async def list_tools(self) -> list[dict]:
        async with httpx.AsyncClient(
            timeout=self._timeout, transport=self._transport
        ) as client:
            session_id = await self._initialize(client)
            result = await self._rpc(client, session_id, "tools/list", {})
            tools = result.get("tools") or []
            return [
                {
                    "name": t["name"],
                    "description": t.get("description") or "",
                    "input_schema": (
                        t.get("inputSchema")
                        or t.get("input_schema")
                        or {"type": "object", "properties": {}}
                    ),
                }
                for t in tools
                if isinstance(t, dict) and t.get("name")
            ]

    async def call_tool(self, name: str, arguments: dict) -> Any:
        async with httpx.AsyncClient(
            timeout=self._timeout, transport=self._transport
        ) as client:
            session_id = await self._initialize(client)
            result = await self._rpc(
                client,
                session_id,
                "tools/call",
                {"name": name, "arguments": arguments or {}},
            )
            text = _extract_content_text(result)
            if result.get("isError"):
                raise RuntimeError(str(text) or f"MCP tool '{name}' returned an error")
            return text
