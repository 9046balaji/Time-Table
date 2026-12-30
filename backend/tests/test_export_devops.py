import pytest
from httpx import AsyncClient, ASGITransport
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app


@pytest.mark.asyncio
async def test_ical_export_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        res = await ac.get("/api/v1/export/ical/faculty/1")
        assert res.status_code == 409
        detail = res.json()["detail"]
        assert "No active published timetable version" in detail or "verified canonical session snapshot" in detail


@pytest.mark.asyncio
async def test_telemetry_metrics_endpoint():
    from app.core.auth import get_current_user
    async def fake_admin():
        return {"sub": "admin@test", "role": "ADMIN", "institution_id": 1}
    app.dependency_overrides[get_current_user] = fake_admin
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
            res = await ac.get("/api/v1/telemetry/metrics")
            assert res.status_code == 200
            data = res.json()
            assert data["status"] in ("UP", "DEGRADED")
            assert "system" in data
            assert "services" in data
    finally:
        app.dependency_overrides.pop(get_current_user, None)
