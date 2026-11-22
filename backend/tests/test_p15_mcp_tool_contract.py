"""Focused MCP dispatcher tests for executable capability and input contracts."""
from typing import Any, Dict
import pytest
from httpx import ASGITransport, AsyncClient
from main import app

from app.services.mcp_timetable_server import MCPRequest, MCPTimetableServer


async def _rpc(req: MCPRequest, db=None) -> Dict[str, Any]:
    res = await MCPTimetableServer.process_rpc_request(req, db=db)
    assert res is not None
    return res


@pytest.mark.asyncio
async def test_tools_list_contains_only_tools_with_real_handlers():
    response = await _rpc(
        MCPRequest(jsonrpc="2.0", id="list", method="tools/list")
    )
    assert {tool["name"] for tool in response["result"]["tools"]} == {
        "detect_room_clashes", "validate_candidate_conflicts"
    }
    advertised = {tool["name"] for tool in response["result"]["tools"]}
    assert advertised == set(MCPTimetableServer.TOOL_HANDLERS)
    assert all(callable(getattr(MCPTimetableServer, handler, None))
               for handler in MCPTimetableServer.TOOL_HANDLERS.values())


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [None, [], "version=2", 7])
async def test_mcp_rejects_non_object_arguments_with_invalid_params(arguments):
    request = MCPRequest(
        jsonrpc="2.0", id="bad-args", method="tools/call",
        params={"name": "detect_room_clashes", "arguments": arguments},
    )
    response = await _rpc(request)
    assert response["error"]["code"] == -32602


@pytest.mark.asyncio
@pytest.mark.parametrize("version_id", [0, -1, "2", True, 1.5])
async def test_mcp_rejects_invalid_version_ids_without_casting(version_id):
    request = MCPRequest(
        jsonrpc="2.0", id="bad-version", method="tools/call",
        params={"name": "detect_room_clashes", "arguments": {"version_id": version_id}},
    )
    response = await _rpc(request)
    assert response["error"]["code"] == -32602


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [
    {},
    {"entries": []},
    {"entries": [{"day": "MON", "period": "1"}]},
    {"entries": [{"day": "", "period": 1}]},
    {"entries": [{"day": "MON", "period": 1, "room": 601}]},
    {"entries": [{"day": "MON", "period": 1, "unexpected": "value"}]},
])
async def test_mcp_rejects_invalid_proof_inputs_with_invalid_params(arguments):
    request = MCPRequest(
        jsonrpc="2.0", id="bad-proof", method="tools/call",
        params={"name": "validate_candidate_conflicts", "arguments": arguments},
    )
    response = await _rpc(request)
    assert response["error"]["code"] == -32602


@pytest.mark.asyncio
@pytest.mark.parametrize("tool_name", [
    "detect_faculty_clashes", "relocate_session_atomic", "find_available_rooms", "not_a_tool",
])
async def test_mcp_does_not_claim_unimplemented_tools_succeeded(tool_name):
    request = MCPRequest(
        jsonrpc="2.0", id="unsupported", method="tools/call",
        params={"name": tool_name, "arguments": {}},
    )
    response = await _rpc(request)
    assert response["error"]["code"] == -32601
    assert "result" not in response


@pytest.mark.asyncio
async def test_mcp_does_not_accept_unadvertised_formal_proof_alias():
    response = await _rpc(MCPRequest(
        jsonrpc="2.0", id="legacy-proof-name", method="tools/call",
        params={"name": "generate_formal_proof_certificate", "arguments": {
            "entries": [{"day": "MON", "period": 1}],
        }},
    ))
    assert response["error"]["code"] == -32601
    assert "result" not in response


@pytest.mark.asyncio
async def test_mcp_rejects_non_object_params_with_protocol_error():
    response = await _rpc(
        MCPRequest(jsonrpc="2.0", id="bad-params", method="tools/call", params=["not", "an", "object"])
    )
    assert response["error"]["code"] == -32602


@pytest.mark.asyncio
async def test_mcp_conflict_tool_accepts_a_valid_minimal_entry():
    response = await _rpc(MCPRequest(
        jsonrpc="2.0", id="valid-proof", method="tools/call",
        params={"name": "validate_candidate_conflicts", "arguments": {
            "entries": [{"day": "MON", "period": 1, "room": "LAB-A", "section": "SEC-A"}],
        }},
    ))
    assert response["result"]["validation_status"] == "NO_CHECKED_CONFLICTS"
    assert response["result"]["evidence_type"] == "BOUNDED_CONFLICT_SCAN"
    assert response["result"]["formal_proof_generated"] is False
    assert response["result"]["accreditation_ready"] is False
    limitations = " ".join(response["result"]["limitations"]).lower()
    assert "not a merkle root or proof certificate" in limitations


def test_legacy_formal_proof_method_is_only_a_bounded_conflict_alias():
    from app.services.enhanced_agent_blueprints import EnhancedValidatorAgent

    entries = [{"day": "MON", "period": 1, "room": "R1", "section": "S1"}]
    agent = EnhancedValidatorAgent()
    legacy = agent.generate_formal_proof_certificate(entries)
    canonical = agent.summarize_candidate_conflicts(entries)
    assert legacy == canonical
    assert legacy["evidence_type"] == "BOUNDED_CONFLICT_SCAN"
    assert legacy["formal_proof_generated"] is False


@pytest.mark.asyncio
async def test_candidate_conflict_summary_endpoint_is_canonical_and_legacy_route_is_deprecated():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://mcp-claims.test") as client:
        payload = {"entries": [{"day": "MON", "period": 1, "room": "R1", "section": "S1"}]}
        canonical = await client.post("/api/v1/agent/enhanced/candidate-conflict-summary", json=payload)
        legacy = await client.post("/api/v1/agent/enhanced/proof-certificate", json=payload)

    assert canonical.status_code == 200, canonical.text
    assert canonical.json()["evidence_type"] == "BOUNDED_CONFLICT_SCAN"
    assert canonical.json()["formal_proof_generated"] is False
    assert legacy.status_code == 200, legacy.text
    assert legacy.json() == canonical.json()
    route = next(route for route in app.routes
                 if getattr(route, "path", None) == "/api/v1/agent/enhanced/proof-certificate")
    assert getattr(route, "deprecated", False) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(("payload", "expected_id"), [
    ([{"jsonrpc": "2.0", "id": "nested", "method": "ping"}], None),
    ({}, None),
    ({"id": "missing-version", "method": "ping"}, "missing-version"),
    ({"jsonrpc": "2.0", "id": 10}, 10),
    ({"jsonrpc": "1.0", "id": 11, "method": "ping"}, 11),
    ({"jsonrpc": "2.0", "id": None, "method": "ping"}, None),
    ({"jsonrpc": "2.0", "id": True, "method": "ping"}, None),
    ({"jsonrpc": "2.0", "id": 1.5, "method": "ping"}, None),
    ({"jsonrpc": "2.0", "id": "", "method": "ping"}, None),
    ({"jsonrpc": "2.0", "id": "bad-method", "method": "  "}, "bad-method"),
])
async def test_mcp_route_rejects_invalid_jsonrpc_envelopes(payload, expected_id):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://mcp-envelope.test") as client:
        response = await client.post("/api/v1/agent/mcp/rpc", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "jsonrpc": "2.0", "id": expected_id,
        "error": {"code": -32600, "message": "Invalid Request"},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("request_id", ["route-string-id", 37])
async def test_mcp_route_preserves_valid_request_id_types(request_id):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://mcp-envelope.test") as client:
        response = await client.post("/api/v1/agent/mcp/rpc", json={
            "jsonrpc": "2.0", "id": request_id, "method": "ping",
        })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == request_id
    assert type(body["id"]) is type(request_id)
    # This custom legacy endpoint retains its established response shape.
    # The official SDK v2 transport is separately tested against the MCP spec.
    assert body["result"] == {"status": "pong"}


@pytest.mark.asyncio
async def test_mcp_route_treats_valid_request_without_id_as_notification():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://mcp-envelope.test") as client:
        response = await client.post("/api/v1/agent/mcp/rpc", json={
            "jsonrpc": "2.0", "method": "ping",
        })
    assert response.status_code == 204
    assert response.content == b""


@pytest.mark.asyncio
async def test_mcp_dispatcher_rejects_wrong_jsonrpc_version_and_preserves_numeric_id():
    response = await MCPTimetableServer.process_rpc_request(
        MCPRequest(jsonrpc="1.0", id=24, method="ping")
    )
    assert response == {
        "jsonrpc": "2.0", "id": 24,
        "error": {"code": -32600, "message": "Invalid Request"},
    }


@pytest.mark.asyncio
async def test_mcp_dispatcher_executes_valid_notification_without_response():
    response = await MCPTimetableServer.process_rpc_request(
        MCPRequest(jsonrpc="2.0", method="ping")
    )
    assert response is None


@pytest.mark.asyncio
@pytest.mark.parametrize("request_id", ["dispatcher-string-id", 42])
async def test_mcp_dispatcher_preserves_valid_string_and_numeric_ids(request_id):
    response = await _rpc(
        MCPRequest(jsonrpc="2.0", id=request_id, method="ping")
    )
    assert response["id"] == request_id
    assert type(response["id"]) is type(request_id)


@pytest.mark.asyncio
async def test_mcp_detect_room_clashes_rejects_missing_database():
    """Calling detect_room_clashes without db session must return -32001 DB_UNAVAILABLE."""
    response = await _rpc(
        MCPRequest(
            jsonrpc="2.0", id="no-db", method="tools/call",
            params={"name": "detect_room_clashes", "arguments": {"version_id": 1}},
        ),
        db=None,
    )
    assert response["error"]["code"] == -32001
    assert "DB_UNAVAILABLE" in response["error"]["message"]


@pytest.mark.asyncio
async def test_mcp_detect_room_clashes_returns_32004_for_unavailable_or_foreign_version(monkeypatch):
    """Calling detect_room_clashes for a foreign tenant version must return -32004 VERSION_NOT_FOUND."""
    from app.services.timetable_service import TimetableService
    from unittest.mock import AsyncMock

    mock_db = object()
    monkeypatch.setattr(
        TimetableService,
        "get_version_timetable",
        AsyncMock(return_value={"version_id": None, "entries": []}),
    )

    response = await _rpc(
        MCPRequest(
            jsonrpc="2.0", id="foreign-version", method="tools/call",
            params={"name": "detect_room_clashes", "arguments": {"version_id": 9999}},
        ),
        db=mock_db,
    )
    assert response["error"]["code"] == -32004
    assert "VERSION_NOT_FOUND" in response["error"]["message"]


@pytest.mark.asyncio
async def test_mcp_detect_room_clashes_rejects_extra_parameters():
    """detect_room_clashes rejects extraneous arguments with -32602."""
    response = await _rpc(
        MCPRequest(
            jsonrpc="2.0", id="extra-params", method="tools/call",
            params={"name": "detect_room_clashes", "arguments": {
                "version_id": 1, "unauthorized_override": "true",
            }},
        )
    )
    assert response["error"]["code"] == -32602
    assert "accepts only version_id" in response["error"]["message"]
