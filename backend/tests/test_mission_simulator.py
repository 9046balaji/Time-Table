import pytest
from httpx import AsyncClient, ASGITransport
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app


@pytest.mark.asyncio
async def test_mission_simulator_all_scenarios():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create Session
        res = await client.post(
            "/api/v1/agent/sessions",
            json={"goal": "Test mission simulator scenarios", "priority": ["hard_constraints"]},
        )
        assert res.status_code == 200
        session_id = res.json()["id"]

        from app.api.v1.agent import _last_simulation_times, _in_progress_simulations
        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 1. Room Failure
        rf_res = await client.post(
            "/api/v1/agent/simulate/room_failure",
            json={"session_id": session_id, "target_code": "604", "affected_sections": ["II AIML-A"]},
        )
        assert rf_res.status_code == 200
        rf_data = rf_res.json()
        assert rf_data["scenario"] == "room_failure"
        assert rf_data["event_type"] == "ROOM_UNAVAILABLE"
        assert "repair_recommendation" in rf_data

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 2. Faculty Absence
        fa_res = await client.post(
            "/api/v1/agent/simulate/faculty_absence",
            json={"session_id": session_id, "target_code": "Dr. S. Srikantha Reddy"},
        )
        assert fa_res.status_code == 200
        fa_data = fa_res.json()
        assert fa_data["scenario"] == "faculty_absence"
        assert fa_data["event_type"] == "FACULTY_UNAVAILABLE"

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 3. Capacity Surge
        cs_res = await client.post(
            "/api/v1/agent/simulate/capacity_surge",
            json={"session_id": session_id, "target_code": "601", "extra": {"new_student_count": 95}},
        )
        assert cs_res.status_code == 200
        assert cs_res.json()["scenario"] == "capacity_surge"

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 4. Priority Reroute
        pr_res = await client.post(
            "/api/v1/agent/simulate/priority_reroute",
            json={"session_id": session_id, "target_code": "IV AIML-A"},
        )
        assert pr_res.status_code == 200
        assert pr_res.json()["scenario"] == "priority_reroute"

        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # 5. Constraint Adjustment
        ca_res = await client.post(
            "/api/v1/agent/simulate/constraint_adjustment",
            json={"session_id": session_id, "target_code": "HC-08"},
        )
        assert ca_res.status_code == 200
        assert ca_res.json()["scenario"] == "constraint_adjustment"


@pytest.mark.asyncio
async def test_mission_simulator_rate_limiting_cooldown_enforced(monkeypatch):
    """Verify that rapid consecutive simulation requests trigger HTTP 429 cooldown."""
    import time
    clock = {'now': 100.0}
    monkeypatch.setattr(time, 'time', lambda: clock['now'])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create Session
        res = await client.post(
            "/api/v1/agent/sessions",
            json={"goal": "Test mission simulator cooldown enforcement", "priority": ["hard_constraints"]},
        )
        assert res.status_code == 200
        session_id = res.json()["id"]

        from app.api.v1.agent import _last_simulation_times, _in_progress_simulations
        _last_simulation_times.clear()
        _in_progress_simulations.clear()

        # Call 1: Should succeed
        res1 = await client.post(
            "/api/v1/agent/simulate/room_failure",
            json={"session_id": session_id, "target_code": "604", "affected_sections": ["II AIML-A"]},
        )
        assert res1.status_code == 200

        # Call 2: Immediate follow-up WITHOUT clearing _last_simulation_times MUST trigger 429
        res2 = await client.post(
            "/api/v1/agent/simulate/faculty_absence",
            json={"session_id": session_id, "target_code": "Dr. S. Srikantha Reddy"},
        )
        assert res2.status_code == 429, f"Expected 429 Too Many Requests, got {res2.status_code}: {res2.text}"
        assert "Simulation cooldown active" in res2.json()["detail"]

        # Advance only the API cooldown clock; scheduler timing cannot affect this assertion.
        clock['now'] += 1.05
        res3 = await client.post(
            "/api/v1/agent/simulate/faculty_absence",
            json={"session_id": session_id, "target_code": "Dr. S. Srikantha Reddy"},
        )
        assert res3.status_code == 200, res3.text
        assert res3.json()["scenario"] == "faculty_absence"

