"""P15 acceptance tests for the SDK v2 Streamable HTTP endpoint."""

import pytest
pytest.importorskip("mcp.server.mcpserver", reason="P15 transport requires the pinned MCP SDK v2")

from fastapi import HTTPException
from httpx2 import ASGITransport, AsyncClient
import mcp
from typing import Any
Client: Any = getattr(mcp, "Client", None)
from mcp.client.streamable_http import streamable_http_client

from main import app
from app.services import mcp_v2_server
from app.services.mcp_timetable_server import MCPTimetableServer
from app.core.tenant_context import current_institution_id


async def _test_auth(connection):
    if connection.headers.get("authorization") != "Bearer accepted-test-token":
        raise HTTPException(status_code=401, detail="invalid credentials")
    return {"institution_id": 901, "sub": "p15-test", "role": "ADMIN"}


@pytest.mark.asyncio
async def test_mcp_v2_requires_verified_membership_before_protocol_processing(monkeypatch):
    monkeypatch.setattr(mcp_v2_server, "authenticated_connection_user", _test_auth)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        missing = await client.post(
            "/api/v1/agent/mcp/v2/",
            json={"jsonrpc": "2.0", "id": "probe", "method": "server/discover"},
            headers={"Mcp-Protocol-Version": "2026-07-28", "Mcp-Method": "server/discover"},
        )
        invalid = await client.post(
            "/api/v1/agent/mcp/v2/",
            json={"jsonrpc": "2.0", "id": "probe", "method": "server/discover"},
            headers={
                "Authorization": "Bearer rejected-test-token",
                "Mcp-Protocol-Version": "2026-07-28",
                "Mcp-Method": "server/discover",
            },
        )
    assert missing.status_code == 401
    assert invalid.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("institution_id", [None, 0, -1, True, "901"])
async def test_mcp_v2_rejects_invalid_tenant_membership_before_sdk_processing(
    monkeypatch, institution_id,
):
    async def malformed_membership(_connection):
        return {"institution_id": institution_id, "sub": "p15-test", "role": "ADMIN"}

    monkeypatch.setattr(mcp_v2_server, "authenticated_connection_user", malformed_membership)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost",
        headers={"Authorization": "Bearer accepted-test-token"},
    ) as client:
        response = await client.post(
            "/api/v1/agent/mcp/v2/",
            json={"jsonrpc": "2.0", "id": "probe", "method": "server/discover"},
            headers={"Mcp-Protocol-Version": "2026-07-28", "Mcp-Method": "server/discover"},
        )

    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication or institution membership is required."}


@pytest.mark.asyncio
async def test_official_sdk_client_discovers_and_calls_only_bounded_tools(monkeypatch):
    monkeypatch.setattr(mcp_v2_server, "authenticated_connection_user", _test_auth)
    prior_tenant = current_institution_id()
    observed_tenants = []
    original_dispatch = MCPTimetableServer.process_rpc_request

    async def record_tenant(cls, request, db=None):
        observed_tenants.append(current_institution_id())
        return await original_dispatch(request, db=db)

    monkeypatch.setattr(
        MCPTimetableServer,
        "process_rpc_request",
        classmethod(record_tenant),
    )
    async with mcp_v2_server.mcp_server.session_manager.run():
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://localhost",
            headers={"Authorization": "Bearer accepted-test-token"},
        ) as http_client:
            async with Client(
                streamable_http_client(
                    "http://localhost/api/v1/agent/mcp/v2/", http_client=http_client
                ),
                mode="auto",
            ) as client:
                assert client.protocol_version == "2026-07-28"
                tools = await client.list_tools()
                assert {tool.name for tool in tools.tools} == {
                    "detect_room_clashes",
                    "validate_candidate_conflicts",
                }
                result = await client.call_tool(
                    "validate_candidate_conflicts",
                    {"entries": [{"day": "MON", "period": 1}]},
                )
                assert result.is_error is not True
                assert result.structured_content["validation_status"] == "NO_CHECKED_CONFLICTS"
                assert result.structured_content["formal_proof_generated"] is False
                # Tenant identity is fixed from verified membership, never an
                # MCP argument, and the request-local context is reset afterward.
                assert current_institution_id() == prior_tenant
                foreign_tenant = await client.call_tool(
                    "validate_candidate_conflicts",
                    {"entries": [{"day": "MON", "period": 1}], "institution_id": 902},
                )
                assert foreign_tenant.is_error is not True
                assert foreign_tenant.structured_content["validation_status"] == "NO_CHECKED_CONFLICTS"
                assert current_institution_id() == prior_tenant
                assert observed_tenants == [901, 901]


def test_host_lifespan_owns_sdk_session_manager_once():
    assert any(
        getattr(route, "path", None) == "/api/v1/agent/mcp/v2"
        for route in app.routes
    )
    assert mcp_v2_server.mcp_server.session_manager is not None
