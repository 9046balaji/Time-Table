import asyncio
import sys
from typing import Any

import pytest
from fastapi import HTTPException, WebSocketException
from starlette.websockets import WebSocket

from app.core.database import (
    _watch_websocket_auth,
    establish_tenant_context,
    ensure_websocket_auth,
)


pytestmark = pytest.mark.no_db


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows heart environment stalls while creating asyncio self-pipe sockets; run this async security check on Linux.",
)
def test_unauthenticated_websocket_dependency_rejects_before_yielding():
    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "scheme": "ws",
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
        "root_path": "",
        "path": "/ws",
        "raw_path": b"/ws",
        "query_string": b"",
        "headers": [],
        "subprotocols": [],
        "state": {},
        "extensions": {},
    }

    async def receive():
        return {"type": "websocket.connect"}

    async def send(_message):
        return None

    websocket = WebSocket(scope, receive, send)
    dependency = establish_tenant_context(websocket)

    async def assert_rejected_before_entering_endpoint():
        with pytest.raises(WebSocketException) as rejected:
            await dependency.__anext__()
        assert rejected.value.code == 4401

    asyncio.run(assert_rejected_before_entering_endpoint())


@pytest.mark.parametrize(
    ("status_code", "expected_close_code"),
    [(401, 4401), (403, 4401), (503, 1011)],
)
def test_open_websocket_closes_when_shared_auth_revalidation_fails(
    status_code,
    expected_close_code,
):
    class FakeState:
        revalidate_auth: Any = None

    class FakeWebSocket:
        def __init__(self):
            self.state = FakeState()
            self.close_calls = []

        async def close(self, code, reason):
            self.close_calls.append((code, reason))

    websocket = FakeWebSocket()

    async def reject_revalidation():
        raise HTTPException(status_code=status_code, detail="revalidation failed")

    websocket.state.revalidate_auth = reject_revalidation

    async def run_check():
        with pytest.raises(HTTPException):
            await ensure_websocket_auth(websocket)

    asyncio.run(run_check())
    assert websocket.close_calls == [
        (
            expected_close_code,
            "Authentication expired" if expected_close_code == 4401 else "Authentication unavailable",
        )
    ]


def test_open_websocket_revalidates_before_returning_protected_identity():
    class FakeState:
        revalidate_auth: Any = None

    class FakeWebSocket:
        def __init__(self):
            self.state = FakeState()
            self.close_calls = []

        async def close(self, code, reason):
            self.close_calls.append((code, reason))

    websocket = FakeWebSocket()
    identity = {
        "sub": "member@vfstr.test",
        "role": "DEPT_COORDINATOR",
        "institution_id": 1,
    }

    async def accept_revalidation():
        return identity

    websocket.state.revalidate_auth = accept_revalidation
    assert asyncio.run(ensure_websocket_auth(websocket)) == identity
    assert websocket.close_calls == []


def test_idle_websocket_is_closed_after_revalidation_detects_revocation(monkeypatch):
    from starlette.websockets import WebSocketState
    import app.core.database as database_module

    class FakeState:
        revalidate_auth: Any = None

    class FakeWebSocket:
        def __init__(self):
            self.state = FakeState()
            self.client_state = WebSocketState.CONNECTED
            self.close_calls = []

        async def close(self, code, reason):
            self.close_calls.append((code, reason))
            self.client_state = WebSocketState.DISCONNECTED

    websocket = FakeWebSocket()

    async def reject_revalidation():
        raise HTTPException(status_code=401, detail="revoked")

    async def immediate_sleep(_seconds):
        return None

    websocket.state.revalidate_auth = reject_revalidation
    monkeypatch.setattr(database_module.asyncio, "sleep", immediate_sleep)
    asyncio.run(_watch_websocket_auth(websocket))
    assert websocket.close_calls == [(4401, "Authentication expired")]


@pytest.mark.parametrize("manager_kind", ["agent", "telemetry"])
def test_websocket_managers_do_not_send_after_revocation(manager_kind):
    from app.services.agent_websocket_manager import AgentWebSocketManager
    from app.services.telemetry_service import TelemetryWebSocketManager

    class FakeState:
        revalidate_auth: Any = None

    class FakeWebSocket:
        def __init__(self):
            self.state = FakeState()
            self.close_calls = []
            self.sent = []

        async def close(self, code, reason):
            self.close_calls.append((code, reason))

        async def send_json(self, message):
            self.sent.append(message)

        async def send_text(self, message):
            self.sent.append(message)

    websocket: Any = FakeWebSocket()

    async def reject_revalidation():
        raise HTTPException(status_code=401, detail="revoked")

    websocket.state.revalidate_auth = reject_revalidation
    if manager_kind == "agent":
        agent_manager = AgentWebSocketManager()
        getattr(agent_manager, "active_connections")[7] = {websocket}

        async def broadcast():
            await agent_manager.broadcast_event(7, {"type": "protected"})

        asyncio.run(broadcast())
        assert 7 not in agent_manager.active_connections
    else:
        telemetry_manager = TelemetryWebSocketManager()
        getattr(telemetry_manager, "active_connections")[1] = {websocket}
        getattr(telemetry_manager, "_connection_tenants")[websocket] = 1

        async def broadcast():
            await telemetry_manager.broadcast(1, {"type": "protected"})

        asyncio.run(broadcast())
        assert websocket not in telemetry_manager._connection_tenants

    assert websocket.sent == []
    assert websocket.close_calls == [(4401, "Authentication expired")]
