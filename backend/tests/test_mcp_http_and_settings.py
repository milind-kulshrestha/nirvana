"""Tests for HTTP MCP transport, concurrent assembly, and Settings test route (Epic H5 / #205)."""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.lib.agent.tool_protocol import ToolClassification
from app.lib.files import base as files_base
from app.lib.files import mcp_servers as mcp_files
from app.lib.files.base import FrontmatterError
from app.lib.mcp.bridge import assemble_mcp_tools
from app.lib.mcp.http import HttpMCPConnection
from app.models.user import User
from app.routes import settings as settings_routes
from app.routes.auth import get_current_user


@pytest.fixture
def isolated_mcp(tmp_path, monkeypatch):
    monkeypatch.setattr(files_base, "NIRVANA_ROOT", tmp_path)
    files_base.invalidate_caches("mcp-servers")
    yield tmp_path
    files_base.invalidate_caches("mcp-servers")


class TestHttpMCPConfigValidation:
    def test_save_and_load_http_mcp_server(self, isolated_mcp):
        srv = mcp_files.save_server(
            "broker-http",
            {
                "name": "Broker HTTP",
                "description": "Remote market MCP",
                "transport": "http",
                "url": "https://mcp.example.com/v1",
                "headers": {"Authorization": "Bearer tok"},
                "enabled": True,
            },
        )
        assert srv.transport == "http"
        assert srv.url == "https://mcp.example.com/v1"
        assert srv.headers == {"Authorization": "Bearer tok"}
        assert srv.to_dict()["url"] == "https://mcp.example.com/v1"

    def test_http_mcp_rejects_missing_or_non_http_url(self, isolated_mcp):
        with pytest.raises(FrontmatterError):
            mcp_files.save_server(
                "bad-http",
                {
                    "name": "Bad",
                    "description": "d",
                    "transport": "http",
                    "url": "ftp://example.com",
                },
            )


class TestHttpMCPConnection:
    def test_list_tools_and_call_tool_over_json_and_sse(self, isolated_mcp):
        calls: list[dict] = []

        def mock_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            calls.append({"method": body.get("method"), "session": request.headers.get("mcp-session-id")})
            method = body.get("method")
            req_id = body.get("id")
            if method == "initialize":
                return httpx.Response(
                    200,
                    headers={"Mcp-Session-Id": "sess-42"},
                    json={
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"protocolVersion": "2025-03-26", "capabilities": {}},
                    },
                )
            if method == "notifications/initialized":
                return httpx.Response(202)
            if method == "tools/list":
                # Test Streamable-HTTP SSE response parsing
                sse = (
                    "event: message\n"
                    "data: "
                    + json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "tools": [
                                    {
                                        "name": "get_option_chain",
                                        "description": "Fetch live options chain",
                                        "inputSchema": {
                                            "type": "object",
                                            "properties": {"symbol": {"type": "string"}},
                                        },
                                    }
                                ]
                            },
                        }
                    )
                    + "\n\n"
                )
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    text=sse,
                )
            if method == "tools/call":
                sym = body["params"]["arguments"]["symbol"]
                return httpx.Response(
                    200,
                    json={
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": f"chain for {sym}"}],
                            "isError": False,
                        },
                    },
                )
            return httpx.Response(404)

        srv = mcp_files.save_server(
            "options-http",
            {
                "name": "Options MCP",
                "description": "Options data",
                "transport": "http",
                "url": "https://mcp.example.com/mcp",
            },
        )
        transport = httpx.MockTransport(mock_handler)
        conn = HttpMCPConnection(srv, transport=transport)

        tools = asyncio.run(conn.list_tools())
        assert len(tools) == 1
        assert tools[0]["name"] == "get_option_chain"

        out = asyncio.run(conn.call_tool("get_option_chain", {"symbol": "NVDA"}))
        assert out == "chain for NVDA"
        # Session id propagated after initialize
        assert any(c["method"] == "tools/list" and c["session"] == "sess-42" for c in calls)


class TestConcurrentMultiServerAssemblyAndRoute:
    def test_assembles_multiple_servers_concurrently_and_isolates_slow_timeout(
        self, isolated_mcp
    ):
        s_fast = mcp_files.save_server(
            "fast-srv",
            {
                "name": "Fast",
                "description": "Fast server",
                "transport": "http",
                "url": "https://fast.example.com",
            },
        )
        s_slow = mcp_files.save_server(
            "slow-srv",
            {
                "name": "Slow",
                "description": "Hangs",
                "transport": "http",
                "url": "https://slow.example.com",
                "timeout_seconds": 0.1,
            },
        )

        class FastConn:
            async def list_tools(self):
                return [{"name": "ping", "description": "pong", "input_schema": {"type": "object", "properties": {}}}]

            async def call_tool(self, name, arguments):
                return "pong"

        class SlowConn:
            async def list_tools(self):
                await asyncio.sleep(5)
                return []

            async def call_tool(self, name, arguments):
                return ""

        async def fake_connect(srv):
            return FastConn() if srv.slug == "fast-srv" else SlowConn()

        tools = asyncio.run(
            assemble_mcp_tools(servers=[s_fast, s_slow], connect=fake_connect)
        )
        assert [t.name for t in tools] == ["mcp__fast-srv__ping"]
        # Hard invariant: every MCP tool defaults to WRITE -> Ask permission gate
        assert tools[0].classification == ToolClassification.WRITE

    def test_settings_test_mcp_endpoint_reports_discovered_tools(
        self, isolated_mcp, monkeypatch
    ):
        mcp_files.save_server(
            "demo-http",
            {
                "name": "Demo HTTP",
                "description": "Demo",
                "transport": "http",
                "url": "https://demo.example.com",
            },
        )

        class FakeConn:
            async def list_tools(self):
                return [{"name": "quote", "description": "Get quote"}]

            async def call_tool(self, name, arguments):
                return {}

        async def fake_connect(srv):
            return FakeConn()

        from app.lib.mcp import bridge

        monkeypatch.setattr(bridge, "_connect_default", fake_connect)

        test_app = FastAPI()
        test_app.include_router(settings_routes.router, prefix="/api/settings")
        dummy = User(id=1, email="local@nirvana.app", password_hash="x")
        test_app.dependency_overrides[get_current_user] = lambda: dummy
        client = TestClient(test_app)

        res = client.post("/api/settings/mcp-servers/demo-http/test")
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["tool_count"] == 1
        assert body["tools"][0]["name"] == "mcp__demo-http__quote"
