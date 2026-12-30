"""
VFSTR ACSE Automated Timetable Scheduler — Phase 0.1D Endpoint Authorization Matrix Suite
========================================================================================
Automated regression tests verifying:
1. Complete Route Coverage: Every sensitive endpoint is guarded by authentication.
2. Public Exception Whitelist: Exactly 6 public exceptions are registered and justified.
3. HTTP 401 Unauthorized: Unauthenticated read/write/solve requests are rejected.
4. HTTP 403 Forbidden: Authenticated non-admin roles (e.g. STUDENT) cannot access admin routes.
5. WebSocket 4401 Rejection: Unauthenticated or tampered WebSockets terminate with code 4401.
6. Removed legacy webhook routes remain unavailable.
"""

import inspect
import pytest
from fastapi.testclient import TestClient
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.params import Depends
from starlette.websockets import WebSocketDisconnect

from main import app
from app.core.auth import get_current_user
from app.core.database import establish_tenant_context

pytestmark = pytest.mark.no_db

PUBLIC_EXCEPTION_PATHS = {
    "/health",
    "/api/v1/health",
    "/ready",
    "/ready/jobs",
    "/api/v1/auth/token",
    "/api/v1/auth/login",
    # Authenticates via HMAC-SHA256 signed feed token + Redis jti revocation check
    "/api/v1/calendar/signed/{token}.ics",
}


def _extract_route_dependencies(route: APIRoute) -> list[str]:
    """Extract declared dependencies from both router-level and endpoint signatures."""
    deps = []
    for d in route.dependencies:
        deps.append(getattr(d.dependency, "__name__", str(d.dependency)))
    for p in inspect.signature(route.endpoint).parameters.values():
        if isinstance(p.default, Depends):
            deps.append(getattr(p.default.dependency, "__name__", str(p.default.dependency)))
    return deps


def test_complete_route_tree_has_zero_unauthenticated_sensitive_endpoints():
    """Verify that every single registered route is either an approved public exception or authenticated."""
    unauthenticated_sensitive = []

    for route in app.routes:
        if isinstance(route, APIRoute):
            if route.path in PUBLIC_EXCEPTION_PATHS:
                continue
            deps = _extract_route_dependencies(route)
            has_auth = any(
                "tenant_context" in d
                or "get_db" in d
                or "get_current_user" in d
                or "role_verifier" in d
                for d in deps
            )
            if not has_auth:
                unauthenticated_sensitive.append((route.path, route.methods, deps))
        elif isinstance(route, APIWebSocketRoute):
            # All WebSocket routes must have tenant_context
            deps = [getattr(d.dependency, "__name__", str(d.dependency)) for d in route.dependencies]
            has_auth = any("tenant_context" in d for d in deps)
            if not has_auth:
                unauthenticated_sensitive.append((route.path, ["WEBSOCKET"], deps))

    assert unauthenticated_sensitive == [], f"Found unauthenticated sensitive routes: {unauthenticated_sensitive}"


def test_public_exceptions_strictly_match_approved_whitelist():
    """Ensure no unauthorized routes slip into public exceptions."""
    actual_public = set()
    for route in app.routes:
        if isinstance(route, APIRoute):
            deps = _extract_route_dependencies(route)
            has_auth = any(
                "tenant_context" in d
                or "get_db" in d
                or "get_current_user" in d
                or "role_verifier" in d
                for d in deps
            )
            if not has_auth:
                actual_public.add(route.path)

    assert actual_public == PUBLIC_EXCEPTION_PATHS, (
        f"Public exceptions mismatch! Extra: {actual_public - PUBLIC_EXCEPTION_PATHS}, Missing: {PUBLIC_EXCEPTION_PATHS - actual_public}"
    )


def test_unauthorized_read_write_solve_requests_return_401():
    """Verify that sensitive core endpoints reject unauthenticated HTTP requests with 401."""
    client = TestClient(app)

    sensitive_probes = [
        ("GET", "/api/v1/sections"),
        ("GET", "/api/v1/faculty"),
        ("GET", "/api/v1/rooms"),
        ("GET", "/api/v1/timetable"),
        ("GET", "/api/v1/constraints"),
        ("POST", "/api/v1/solve/"),
        ("GET", "/api/v1/telemetry/live-full"),
        ("GET", "/api/v1/calendar/faculty/1.ics"),
        ("POST", "/api/v1/substitute/absence"),
        ("GET", "/api/v1/substitute/dispatches"),
    ]

    for method, path in sensitive_probes:
        response = client.request(method, path)
        assert response.status_code == 401, (
            f"Expected 401 for unauthenticated {method} {path}, got {response.status_code}"
        )


def test_role_restricted_endpoints_deny_non_admin_role_with_403():
    """Verify that an authenticated user with a STUDENT role receives 403 Forbidden on admin configuration."""
    client = TestClient(app)
    async def authenticated_student():
        return {
            "sub": "student@vfstr.ac.in",
            "role": "STUDENT",
            "institution_id": 1,
            "dept_id": 1,
        }

    async def authenticated_tenant_context():
        yield

    app.dependency_overrides[get_current_user] = authenticated_student
    app.dependency_overrides[establish_tenant_context] = authenticated_tenant_context

    admin_probes = [
        ("GET", "/api/v1/configure/settings"),
        ("GET", "/api/v1/configure/faculty"),
        ("GET", "/api/v1/configure/rooms"),
        ("GET", "/api/v1/configure/sections"),
        ("POST", "/api/v1/import/excel"),
    ]

    for method, path in admin_probes:
        response = client.request(method, path)
        assert response.status_code == 403, f"Expected 403 for {method} with authenticated STUDENT role, got {response.status_code}"

    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(establish_tenant_context, None)


def test_websockets_deny_unauthenticated_and_tampered_connections_with_code_4401():
    """Verify that all 3 WebSocket endpoints reject unauthenticated or forged handshakes with code 4401."""
    client = TestClient(app)

    ws_endpoints = [
        "/api/v1/agent/stream/1",
        "/api/v1/solve/run_probe/stream",
        "/api/v1/telemetry/ws",
    ]

    for ws_path in ws_endpoints:
        # 1. Unauthenticated connection (no subprotocol token)
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(ws_path):
                pass
        assert exc_info.value.code == 4401, f"Expected 4401 close code for {ws_path}, got {exc_info.value.code}"

        # 2. Tampered token in subprotocol
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(ws_path, subprotocols=["vfstr-auth", "tampered.jwt.signature"]):
                pass
        assert exc_info.value.code == 4401, f"Expected 4401 for tampered token on {ws_path}, got {exc_info.value.code}"


def test_removed_twilio_webhook_aliases_return_404():
    """The retired provider aliases are absent and unreachable over HTTP."""
    registered_http_paths = {
        route.path for route in app.routes if isinstance(route, APIRoute)
    }
    client = TestClient(app)
    for path in (
        "/api/v1/substitute/webhook/whatsapp",
        "/api/v1/substitute/whatsapp-webhook",
    ):
        assert path not in registered_http_paths
        response = client.post(path, data={"Body": "YES"})
        assert response.status_code == 404
