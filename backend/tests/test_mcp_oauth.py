"""Tests for MCP OAuth 2.1 + PKCE + DCR, auto-refresh, pagination, routes, and cleanup."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.lib.files import base as files_base
from app.lib.files import cleanup as files_cleanup
from app.lib.files import mcp_servers as mcp_files
from app.lib.mcp import oauth as mcp_oauth
from app.lib.mcp.http import HttpMCPConnection
from app.models.user import User
from app.routes import settings as settings_routes
from app.routes.auth import get_current_user


@pytest.fixture
def isolated_mcp(tmp_path, monkeypatch):
    monkeypatch.setattr(files_base, "NIRVANA_ROOT", tmp_path)
    files_base.invalidate_caches("mcp-servers")
    with mcp_oauth._pending_lock:
        mcp_oauth._pending_sessions.clear()
    yield tmp_path
    files_base.invalidate_caches("mcp-servers")
    with mcp_oauth._pending_lock:
        mcp_oauth._pending_sessions.clear()


def _build_mock_oauth_transport(
    *,
    server_url: str = "https://api.ibkr.com/v1/api/mcp-public",
    issuer: str = "https://auth.ibkr.com",
    expected_token: str = "tok-initial",
    refreshed_token: str = "tok-refreshed",
    captured: dict | None = None,
):
    """Simulate a full RFC 9728 + RFC 8414 + RFC 7591 + Streamable HTTP MCP server."""
    log = captured if captured is not None else {}
    log.setdefault("requests", [])
    log.setdefault("dcr_calls", 0)
    log.setdefault("refresh_calls", 0)
    log.setdefault("revocations", 0)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        log["requests"].append((request.method, url))

        # 1. Protected Resource Metadata (RFC 9728)
        if url == "https://api.ibkr.com/.well-known/oauth-protected-resource/v1/api/mcp-public":
            return httpx.Response(
                200,
                json={
                    "resource": server_url,
                    "authorization_servers": [issuer],
                    "scopes_supported": ["mcp.read", "mcp.write"],
                },
            )

        # 2. Authorization Server Metadata (RFC 8414)
        if url == f"{issuer}/.well-known/oauth-authorization-server":
            return httpx.Response(
                200,
                json={
                    "issuer": issuer,
                    "authorization_endpoint": f"{issuer}/oauth/authorize",
                    "token_endpoint": f"{issuer}/oauth/token",
                    "registration_endpoint": f"{issuer}/oauth/register",
                    "revocation_endpoint": f"{issuer}/oauth/revoke",
                    "token_endpoint_auth_methods_supported": ["none"],
                },
            )

        # 3. Dynamic Client Registration (RFC 7591)
        if url == f"{issuer}/oauth/register" and request.method == "POST":
            log["dcr_calls"] += 1
            body = json.loads(request.content.decode("utf-8"))
            log["dcr_payload"] = body
            return httpx.Response(
                201,
                json={
                    "client_id": "dcr-client-999",
                    "redirect_uris": body["redirect_uris"],
                },
            )

        # 4. Token Endpoint (authorization_code & refresh_token)
        if url == f"{issuer}/oauth/token" and request.method == "POST":
            form = parse_qs(request.content.decode("utf-8"))
            grant = (form.get("grant_type") or [""])[0]
            if grant == "authorization_code":
                log["token_exchange_form"] = {k: v[0] for k, v in form.items()}
                return httpx.Response(
                    200,
                    json={
                        "access_token": expected_token,
                        "refresh_token": "ref-123",
                        "token_type": "Bearer",
                        "expires_in": 3600,
                        "scope": "mcp.read",
                    },
                )
            if grant == "refresh_token":
                log["refresh_calls"] += 1
                return httpx.Response(
                    200,
                    json={
                        "access_token": refreshed_token,
                        "refresh_token": "ref-456",
                        "token_type": "Bearer",
                        "expires_in": 3600,
                    },
                )
            return httpx.Response(400, json={"error": "unsupported_grant_type"})

        # 5. Revocation Endpoint
        if url == f"{issuer}/oauth/revoke" and request.method == "POST":
            log["revocations"] += 1
            return httpx.Response(200)

        # 6. MCP Endpoint (Streamable HTTP)
        if url == server_url and request.method == "POST":
            auth_hdr = request.headers.get("authorization")
            active_token = log.get("active_token", expected_token)
            if auth_hdr != f"Bearer {active_token}":
                return httpx.Response(
                    401,
                    headers={
                        "WWW-Authenticate": (
                            'Bearer resource_metadata="https://api.ibkr.com/.well-known/'
                            'oauth-protected-resource/v1/api/mcp-public", scope="mcp.read"'
                        )
                    },
                    json={"error": "unauthorized"},
                )

            body = json.loads(request.content.decode("utf-8"))
            method = body.get("method")
            req_id = body.get("id")
            if method == "initialize":
                return httpx.Response(
                    200,
                    headers={"Mcp-Session-Id": "ibkr-sess-1"},
                    json={
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"protocolVersion": "2025-03-26", "capabilities": {}},
                    },
                )
            if method == "notifications/initialized":
                return httpx.Response(202)
            if method == "tools/list":
                log["last_protocol_header"] = request.headers.get("mcp-protocol-version")
                cursor = (body.get("params") or {}).get("cursor")
                if not cursor:
                    return httpx.Response(
                        200,
                        json={
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "tools": [
                                    {
                                        "name": "get_price_snapshot",
                                        "description": "Live quote",
                                        "inputSchema": {"type": "object", "properties": {}},
                                    }
                                ],
                                "nextCursor": "page-2",
                            },
                        },
                    )
                return httpx.Response(
                    200,
                    json={
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "tools": [
                                {
                                    "name": "get_price_history",
                                    "description": "Historical bars",
                                    "inputSchema": {"type": "object", "properties": {}},
                                }
                            ]
                        },
                    },
                )
            if method == "tools/call":
                return httpx.Response(
                    200,
                    json={
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": "AAPL: 225.40"}],
                            "isError": False,
                        },
                    },
                )

        return httpx.Response(404)

    return httpx.MockTransport(handler), log


class TestMcpOAuthFlowAndTransport:
    def test_full_pkce_dcr_flow_paginated_list_and_call(self, isolated_mcp):
        transport, log = _build_mock_oauth_transport()
        server_url = "https://api.ibkr.com/v1/api/mcp-public"
        srv = mcp_files.save_server(
            "ibkr",
            {
                "name": "Interactive Brokers",
                "description": "Official IBKR MCP",
                "transport": "http",
                "url": server_url,
                "enabled": True,
            },
        )

        # Before sign-in, HTTP connection raises McpAuthRequiredError
        conn_unauth = HttpMCPConnection(srv, transport=transport)
        with pytest.raises(mcp_oauth.McpAuthRequiredError) as exc_info:
            asyncio.run(conn_unauth.list_tools())
        assert exc_info.value.slug == "ibkr"
        assert "resource_metadata" in (exc_info.value.www_authenticate or "")

        # Step 1: Start OAuth (discovery + DCR + PKCE S256)
        started = asyncio.run(
            mcp_oauth.start_oauth_flow(
                slug="ibkr",
                server_url=server_url,
                redirect_uri="http://localhost:6900/api/settings/mcp-servers/oauth/callback",
                transport=transport,
            )
        )
        assert log["dcr_calls"] == 1
        auth_url = urlparse(started["authorization_url"])
        qs = parse_qs(auth_url.query)
        assert auth_url.netloc == "auth.ibkr.com"
        assert qs["client_id"] == ["dcr-client-999"]
        assert qs["code_challenge_method"] == ["S256"]
        assert qs["resource"] == [server_url]
        assert qs["scope"] == ["mcp.read"]

        # Verify PKCE S256 challenge matches stored verifier
        pending = mcp_oauth._pending_sessions[started["state"]]
        expected_challenge = (
            base64.urlsafe_b64encode(
                hashlib.sha256(pending.code_verifier.encode("ascii")).digest()
            )
            .rstrip(b"=")
            .decode("ascii")
        )
        assert qs["code_challenge"] == [expected_challenge]

        # Step 2: Complete OAuth callback
        completed = asyncio.run(
            mcp_oauth.complete_oauth_callback(
                code="auth-code-xyz",
                state=started["state"],
                transport=transport,
            )
        )
        assert completed["slug"] == "ibkr"
        assert log["token_exchange_form"]["code"] == "auth-code-xyz"
        assert log["token_exchange_form"]["code_verifier"] == pending.code_verifier

        # State is single-use: replaying it must fail
        with pytest.raises(ValueError):
            asyncio.run(
                mcp_oauth.complete_oauth_callback(
                    code="auth-code-xyz",
                    state=started["state"],
                    transport=transport,
                )
            )

        status = mcp_oauth.get_oauth_status("ibkr", server_url=server_url)
        assert status["connected"] is True
        assert status["has_refresh_token"] is True
        assert "access_token" not in status

        # Step 3: Authenticated list_tools (tests nextCursor pagination + protocol header)
        conn = HttpMCPConnection(srv, transport=transport)
        tools = asyncio.run(conn.list_tools())
        assert [t["name"] for t in tools] == [
            "get_price_snapshot",
            "get_price_history",
        ]
        assert log["last_protocol_header"] == "2025-03-26"

        # Step 4: Authenticated call_tool
        out = asyncio.run(conn.call_tool("get_price_snapshot", {"symbol": "AAPL"}))
        assert out == "AAPL: 225.40"

    def test_auto_refreshes_token_on_401_and_retries(self, isolated_mcp):
        transport, log = _build_mock_oauth_transport(
            expected_token="tok-old",
            refreshed_token="tok-fresh",
        )
        server_url = "https://api.ibkr.com/v1/api/mcp-public"
        srv = mcp_files.save_server(
            "ibkr",
            {
                "name": "IBKR",
                "description": "IBKR",
                "transport": "http",
                "url": server_url,
            },
        )
        # Seed a token the server has already invalidated on its side
        mcp_oauth.save_oauth_state(
            "ibkr",
            {
                "slug": "ibkr",
                "server_url": server_url,
                "resource": server_url,
                "authorization_server": "https://auth.ibkr.com",
                "token_endpoint": "https://auth.ibkr.com/oauth/token",
                "revocation_endpoint": "https://auth.ibkr.com/oauth/revoke",
                "client_id": "dcr-client-999",
                "access_token": "tok-old",
                "refresh_token": "ref-123",
                "expires_at": time.time() + 1800,
            },
        )
        # Server now only accepts tok-fresh -> triggers 401 -> refresh -> retry!
        log["active_token"] = "tok-fresh"

        conn = HttpMCPConnection(srv, transport=transport)
        out = asyncio.run(conn.call_tool("get_price_snapshot", {}))
        assert out == "AAPL: 225.40"
        assert log["refresh_calls"] == 1
        assert mcp_oauth.load_oauth_state("ibkr")["access_token"] == "tok-fresh"

        # Disconnect calls revocation endpoint & deletes local token file
        removed = asyncio.run(mcp_oauth.disconnect_oauth("ibkr", transport=transport))
        assert removed is True
        assert log["revocations"] == 1
        assert mcp_oauth.load_oauth_state("ibkr") is None

    def test_preconfigured_client_id_skips_dcr(self, isolated_mcp):
        transport, log = _build_mock_oauth_transport()
        started = asyncio.run(
            mcp_oauth.start_oauth_flow(
                slug="custom-mcp",
                server_url="https://api.ibkr.com/v1/api/mcp-public",
                redirect_uri="http://localhost:6900/api/settings/mcp-servers/oauth/callback",
                oauth_config={
                    "client_id": "my-static-client",
                    "scopes": ["mcp.read", "market.data"],
                },
                transport=transport,
            )
        )
        assert log["dcr_calls"] == 0
        qs = parse_qs(urlparse(started["authorization_url"]).query)
        assert qs["client_id"] == ["my-static-client"]
        assert qs["scope"] == ["mcp.read market.data"]


class TestMcpOAuthRoutesAndCleanup:
    def _make_client(self) -> TestClient:
        test_app = FastAPI()
        test_app.include_router(settings_routes.router, prefix="/api/settings")
        dummy = User(id=1, email="local@nirvana.app", password_hash="x")
        test_app.dependency_overrides[get_current_user] = lambda: dummy
        return TestClient(test_app)

    def test_routes_status_start_callback_test_and_disconnect(
        self, isolated_mcp, monkeypatch
    ):
        mcp_files.save_server(
            "ibkr",
            {
                "name": "IBKR",
                "description": "IBKR MCP",
                "transport": "http",
                "url": "https://api.ibkr.com/v1/api/mcp-public",
            },
        )
        client = self._make_client()

        # 1. Status initially disconnected
        res = client.get("/api/settings/mcp-servers/oauth-status")
        assert res.status_code == 200
        assert res.json()["ibkr"]["connected"] is False

        # 2. Test endpoint surfaces auth_required=True on McpAuthRequiredError
        class AuthNeededConn:
            async def list_tools(self):
                raise mcp_oauth.McpAuthRequiredError(
                    "Authentication required",
                    slug="ibkr",
                    server_url="https://api.ibkr.com/v1/api/mcp-public",
                )

            async def call_tool(self, name, arguments):
                return None

        async def fake_connect(srv):
            return AuthNeededConn()

        from app.lib.mcp import bridge

        monkeypatch.setattr(bridge, "_connect_default", fake_connect)
        test_res = client.post("/api/settings/mcp-servers/ibkr/test")
        assert test_res.status_code == 200
        body = test_res.json()
        assert body["ok"] is False
        assert body["auth_required"] is True

        # 3. OAuth start route delegates to start_oauth_flow
        async def fake_start(**kwargs):
            return {
                "slug": kwargs["slug"],
                "authorization_url": "https://auth.ibkr.com/authorize?state=st1",
                "state": "st1",
                "redirect_uri": kwargs["redirect_uri"],
                "authorization_server": "https://auth.ibkr.com",
                "scope": "mcp.read",
            }

        monkeypatch.setattr(mcp_oauth, "start_oauth_flow", fake_start)
        start_res = client.post("/api/settings/mcp-servers/ibkr/oauth/start", json={})
        assert start_res.status_code == 200
        assert start_res.json()["authorization_url"].startswith("https://auth.ibkr.com/")

        # 4. Callback error path safely escapes HTML
        err_cb = client.get(
            "/api/settings/mcp-servers/oauth/callback",
            params={"error": "access_denied", "error_description": "<script>alert(1)</script>"},
        )
        assert err_cb.status_code == 400
        assert "<script>alert(1)</script>" not in err_cb.text
        assert "&lt;script&gt;" in err_cb.text

        # 5. Callback success path
        async def fake_complete(*, code, state):
            mcp_oauth.save_oauth_state(
                "ibkr",
                {
                    "slug": "ibkr",
                    "server_url": "https://api.ibkr.com/v1/api/mcp-public",
                    "access_token": "tok-live",
                    "expires_at": time.time() + 3600,
                },
            )
            return {"slug": "ibkr", "authorization_server": "https://auth.ibkr.com"}

        monkeypatch.setattr(mcp_oauth, "complete_oauth_callback", fake_complete)
        ok_cb = client.get(
            "/api/settings/mcp-servers/oauth/callback",
            params={"code": "abc", "state": "st1"},
        )
        assert ok_cb.status_code == 200
        assert "Connected to ibkr" in ok_cb.text
        assert "nirvana-mcp-oauth-complete" in ok_cb.text

        # Status now connected
        res2 = client.get("/api/settings/mcp-servers/oauth-status")
        assert res2.json()["ibkr"]["connected"] is True

        # 6. Disconnect removes token state
        disc = client.delete("/api/settings/mcp-servers/ibkr/oauth")
        assert disc.status_code == 200
        assert disc.json()["removed"] is True
        assert mcp_oauth.load_oauth_state("ibkr") is None

    def test_deep_delete_mcp_server_cleans_oauth_tokens(self, isolated_mcp):
        mcp_files.save_server(
            "ibkr",
            {
                "name": "IBKR",
                "description": "IBKR MCP",
                "transport": "http",
                "url": "https://api.ibkr.com/v1/api/mcp-public",
            },
        )
        mcp_oauth.save_oauth_state(
            "ibkr",
            {
                "slug": "ibkr",
                "server_url": "https://api.ibkr.com/v1/api/mcp-public",
                "access_token": "secret-token",
            },
        )
        assert mcp_oauth.load_oauth_state("ibkr") is not None

        removed = files_cleanup.deep_delete("mcp-servers", "ibkr", db=None)
        assert removed is True
        assert mcp_oauth.load_oauth_state("ibkr") is None
