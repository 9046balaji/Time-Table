import asyncio
import sys

import pytest
from fastapi import WebSocketException
from starlette.websockets import WebSocket

from app.core.database import establish_tenant_context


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
