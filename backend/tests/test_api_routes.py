import pytest
from httpx import AsyncClient, ASGITransport
from main import app
from backend.solver.conflict_checker import faculty_identity_key


@pytest.mark.asyncio
async def test_health_check_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "VFSTR" in data["project"]


@pytest.mark.asyncio
async def test_list_sections_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/sections")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["total"] >= 40
        assert any(s["name"] == "II AIML-A" for s in data["items"])


@pytest.mark.asyncio
async def test_list_faculty_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/faculty")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["count"] > 0
        assert any(faculty_identity_key(f["name"]) == faculty_identity_key("Dr. P. Kalpana") for f in data["items"])


@pytest.mark.asyncio
async def test_list_rooms_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/rooms?type=classroom")
        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert all((r.get("room_type") or r.get("type")) == "classroom" for r in data["items"])



@pytest.mark.asyncio
async def test_validate_timetable_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/validate/5")
        assert response.status_code == 200
        data = response.json()
        assert data["version_id"] is None
        assert data["hard_violations"] == 0
        assert data["status"] == "EMPTY"


@pytest.mark.asyncio
async def test_trigger_solver_endpoint(monkeypatch):
    from app.api.v1 import solve_jobs

    async def no_dispatch(_job):
        return None

    monkeypatch.setattr(solve_jobs, "dispatch_job", no_dispatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        payload = {"algorithm": "CP-SAT", "timeout_seconds": 30}
        response = await client.post("/api/v1/solve", json=payload,
                                     headers={"Idempotency-Key": "test-solve-job"})
        assert response.status_code == 202
        data = response.json()
        assert "run_id" in data
        assert data["status"] == "queued"
        assert data["created"] is True


@pytest.mark.asyncio
async def test_validate_slot_move_aliasing():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        payload = {
            "entry_id": 999999,
            "to_day": "TUE",
            "to_period": 3,
            "room_code": "601",
            "section_name": "II AIML A",
            "faculty_names": ["Dr. S. Srikantha Reddy"],
        }
        response = await client.post("/api/v1/timetable/validate-move", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "is_valid" in data
        assert "target_day" in data
        assert data["target_day"] == "TUE"
        assert data["target_period"] == 3


@pytest.mark.asyncio
async def test_delete_slot_endpoint():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Test deleting a non-existent entry gracefully returns 404
        response = await client.delete("/api/v1/timetable/slot/99999999?version_id=5")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

