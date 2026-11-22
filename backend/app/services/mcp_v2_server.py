"""Official SDK-backed, tenant-protected MCP Streamable HTTP transport.

The legacy JSON-RPC route remains unchanged. This module deliberately exposes
only the two bounded read/validation tools that already have executable
handlers in :mod:`mcp_timetable_server`.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.database import AsyncSessionLocal, authenticated_connection_user
from app.core.tenant_context import (
    current_institution_id,
    reset_current_institution_id,
    set_current_institution_id,
)
from app.services.mcp_timetable_server import MCPRequest, MCPTimetableServer

logger = logging.getLogger(__name__)

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.server.transport_security import TransportSecuritySettings
except ImportError as exc:  # Fail loudly if the pinned production extra is absent.
    raise RuntimeError(
        "The official MCP SDK v2 is required for /api/v1/agent/mcp/v2/."
    ) from exc


def _configured_hosts() -> list[str]:
    """Return explicit host names for the SDK's DNS-rebinding guard."""
    raw = getattr(
        settings,
        "MCP_ALLOWED_HOSTS",
        "localhost,localhost:8000,127.0.0.1,127.0.0.1:8000",
    )
    hosts = [item.strip() for item in raw.split(",") if item.strip()]
    if not hosts:
        raise RuntimeError("MCP_ALLOWED_HOSTS must list at least one trusted host")
    return hosts


def _trusted_origins() -> list[str]:
    """Use the application's configured browser origins for MCP CORS checks."""
    return [origin.rstrip("/") for origin in settings.ALLOWED_ORIGINS]


mcp_server = MCPServer(
    name="VFSTR ACSE Timetable Agent Tools",
    version=settings.VERSION,
    description=(
        "Bounded timetable conflict inspection tools. Results are not a full "
        "curriculum, academic-policy, or accreditation acceptance."
    ),
    instructions=(
        "Use these tools only for bounded conflict checks. A clean conflict scan "
        "does not establish curriculum completeness or academic approval."
    ),
    subscriptions=False,
)


async def _invoke_bounded_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    institution_id = current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise ToolError("An authenticated institution membership is required.")

    request = MCPRequest(
        jsonrpc="2.0",
        id="mcp-v2-tool-call",
        method="tools/call",
        params={"name": name, "arguments": arguments},
    )
    try:
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = institution_id
            response = await MCPTimetableServer.process_rpc_request(request, db=db)
    except Exception as exc:
        logger.exception("MCP v2 bounded tool failed (%s)", name)
        raise ToolError("The timetable check could not be completed.") from exc

    if not isinstance(response, dict) or "error" in response:
        # Do not disclose raw internal validation or database details to clients.
        logger.warning("MCP v2 bounded tool returned an error (%s)", name)
        raise ToolError("The requested timetable check was rejected or unavailable.")
    result = response.get("result")
    if not isinstance(result, dict):
        raise ToolError("The timetable check returned no structured result.")
    return result


@mcp_server.tool(
    description=(
        "Runs a bounded conflict scan against a timetable version owned by the "
        "authenticated institution. It does not certify curriculum demand or policy."
    ),
    structured_output=True,
)
async def detect_room_clashes(version_id: int | None = None) -> dict[str, Any]:
    """Run the existing tenant-scoped room conflict checker."""
    return await _invoke_bounded_tool("detect_room_clashes", {"version_id": version_id})


@mcp_server.tool(
    description=(
        "Checks supplied candidate entries for bounded room, faculty, and section "
        "coordinate conflicts. This is not a formal proof or accreditation certificate."
    ),
    structured_output=True,
)
async def validate_candidate_conflicts(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the existing bounded candidate-conflict checker."""
    return await _invoke_bounded_tool("validate_candidate_conflicts", {"entries": entries})


# The SDK app has no automatic parent FastAPI lifespan when mounted. The host
# app enters this session manager exactly once in its own lifespan.
mcp_v2_app = mcp_server.streamable_http_app(
    streamable_http_path="/",
    stateless_http=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=_configured_hosts(),
        allowed_origins=_trusted_origins(),
    ),
)


class AuthenticatedTenantMCP:
    """Authenticate each MCP HTTP request and bind its verified tenant scope."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await JSONResponse({"detail": "Unsupported MCP transport"}, status_code=404)(
                scope, receive, send
            )
            return

        connection = HTTPConnection(scope)
        try:
            user = await authenticated_connection_user(connection)
            institution_id = user.get("institution_id") if isinstance(user, dict) else None
            if type(institution_id) is not int or institution_id < 1:
                raise HTTPException(status_code=401, detail="Institution membership required")
        except HTTPException as exc:
            headers = dict(exc.headers or {})
            if exc.status_code == 401:
                headers.setdefault("WWW-Authenticate", "Bearer")
            await JSONResponse(
                {"detail": "Authentication or institution membership is required."},
                status_code=exc.status_code,
                headers=headers,
            )(scope, receive, send)
            return
        except Exception as exc:
            logger.warning("MCP v2 authentication unavailable (%s)", type(exc).__name__)
            await JSONResponse(
                {"detail": "Authentication is temporarily unavailable."},
                status_code=503,
                headers={"Retry-After": "3"},
            )(scope, receive, send)
            return

        token = set_current_institution_id(institution_id)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_institution_id(token)


authenticated_mcp_v2_app = AuthenticatedTenantMCP(mcp_v2_app)
