import pytest
from httpx import AsyncClient, ASGITransport
import sys, os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app


@pytest.mark.asyncio
async def test_phase5_mission_simulator_multicycle_scenarios(monkeypatch):
    from app.core.database import AsyncSessionLocal
    from wizard_persistence_support import seed_published_timetable
    async with AsyncSessionLocal() as db:
        await seed_published_timetable(db, version_id=1, section_name="IV AIML-A", room_code="AFTF-12", extra_room_code="604", year_level=4, room_type="gpu_lab")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create session
        res = await client.post(
            "/api/v1/agent/sessions",
            json={"goal": "Test Phase 5 multi-cycle scenario simulation"},
        )
        assert res.status_code == 200
        session_id = res.json()["id"]

        # Cycle 1: Trigger M7 GPU Lab Failure scenario
        gpu_res = await client.post(
            "/api/v1/agent/simulate/gpu_lab_failure",
            json={"session_id": session_id, "target_code": "AFTF-12", "affected_sections": ["IV AIML-A"]}
        )
        assert gpu_res.status_code == 200
        gpu_data = gpu_res.json()
        assert gpu_data["scenario"] == "gpu_lab_failure"
        assert gpu_data["iteration"] >= 2

        # Expire only this test session's cooldown. Mutating the per-session
        # timestamp avoids a wall-clock sleep under parallel test load while
        # leaving production timing and unrelated sessions untouched.
        import time
        from app.api.v1 import agent as agent_api
        agent_api._last_simulation_times[session_id] = time.time() - 1.05

        # Cycle 2: Trigger Faculty Absence scenario sequentially on same session
        fac_res = await client.post(
            "/api/v1/agent/simulate/faculty_absence",
            json={"session_id": session_id, "target_code": "Dr. S. Srikantha Reddy", "affected_sections": ["II AIML-A"]}
        )
        assert fac_res.status_code == 200
        fac_data = fac_res.json()
        assert fac_data["scenario"] == "faculty_absence"
        assert fac_data["iteration"] >= 3
