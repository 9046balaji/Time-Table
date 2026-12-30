"""Linux SDK lane. Exercise an actual loopback socket without a live service."""
import asyncio
import pytest


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_mcp_v2_loopback_rejects_anonymous_client(monkeypatch):
    import httpx
    import uvicorn
    import socket
    from fastapi import HTTPException
    from main import app
    from app.services import mcp_v2_server

    async def deny(connection):
        raise HTTPException(status_code=401,detail="anonymous")
    monkeypatch.setattr(mcp_v2_server,"authenticated_connection_user",deny)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="error"))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(200):
                if server.started or task.done():
                    break
                await asyncio.sleep(.01)
            assert server.started
            async with httpx.AsyncClient(trust_env=False) as client:
                response=await client.post(f"http://127.0.0.1:{port}/api/v1/agent/mcp/v2/",
                    json={"jsonrpc":"2.0","id":"probe","method":"server/discover"},
                    headers={"Mcp-Protocol-Version":"2026-07-28","Mcp-Method":"server/discover"})
            assert response.status_code==401
        finally:
            server.should_exit=True
            await asyncio.wait_for(task,5)
