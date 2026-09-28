import pytest
from httpx import AsyncClient, ASGITransport
from main import app
from app.services.telemetry_service import TelemetryService


@pytest.mark.asyncio
async def test_telemetry_service_gather_full():
    data = await TelemetryService.gather_full_telemetry()
    assert data["status"] == "UP"
    assert "system" in data
    assert "database" in data
    assert "redis" in data
    assert "iot_smartclass" in data
    assert "solver" in data
    assert "agent_society" in data
    assert data["database"]["deadlocks_count"] == 0
    assert len(data["system"]["containers"]) == 5
    assert data["iot_smartclass"]["monitored_rooms_count"] == 58


@pytest.mark.asyncio
async def test_live_full_telemetry_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/telemetry/live-full")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "UP"
        assert body["iot_smartclass"]["monitored_rooms_count"] == 58
        assert "containers" in body["system"]
