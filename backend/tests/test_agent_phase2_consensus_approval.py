import pytest
from httpx import AsyncClient, ASGITransport
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.core.database import async_session_factory
from app.models.academic_year import AcademicYear
from app.models.timetable import TimetableVersion


async def _seed_source_timetable_version() -> int:
    """Seed a tenant-owned source version for the approval flow's production guard."""
    async with async_session_factory() as db:
        year = AcademicYear(
            institution_id=1,
            year=2098,
            semester=1,
            label="Test source timetable",
            is_current=True,
        )
        db.add(year)
        await db.flush()
        version = TimetableVersion(
            institution_id=1,
            academic_year_id=year.id,
            version_label="TEST-SOURCE",
            is_current=True,
            source="MANUAL",
        )
        db.add(version)
        await db.commit()
        return int(version.id)


@pytest.mark.asyncio
async def test_phase2_dynamic_consensus_and_approval_endpoints(monkeypatch):
    await _seed_source_timetable_version()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Create session
        res = await client.post(
            "/api/v1/agent/sessions",
            json={"goal": "Test Phase 2 dynamic consensus and approval gate"},
        )
        assert res.status_code == 200
        session_id = res.json()["id"]

        # Trigger room failure
        rf_res = await client.post(
            "/api/v1/agent/simulate/room_failure",
            json={"session_id": session_id, "target_code": "604", "affected_sections": ["II AIML-A"]},
        )
        assert rf_res.status_code == 200

        # Request repair suggestion
        sug_res = await client.post(
            f"/api/v1/agent/sessions/{session_id}/repair-suggestion",
            json={"room_code": "604", "affected_sections": ["II AIML-A"], "risk_level": "high"},
        )
        assert sug_res.status_code == 200
        sug_data = sug_res.json()
        assert sug_data["approval_required"] is True
        assert sug_data["approval_status"] == "pending_approval"

        # Dynamic consensus check
        c_res = await client.post(
            f"/api/v1/agent/sessions/{session_id}/consensus",
            json={
                "entries": [
                    {"id": "1", "section": "II AIML-A", "day": "MON", "period": 1, "subject": "DS", "room": "601", "faculty": ["Dr. S. Srikantha Reddy"]}
                ]
            }
        )
        assert c_res.status_code == 200
        c_data = c_res.json()
        assert c_data["consensus_passed"] is True

        # The prior consensus request evaluates caller-supplied entries. The
        # legacy approval route correctly re-evaluates the session's distinct,
        # stored repair candidate. Force that candidate's seven-agent gate to
        # dissent so this test covers the fail-closed approval branch instead
        # of assuming the unrelated request body controls approval.
        import app.api.v1.agent as agent_api
        monkeypatch.setattr(
            agent_api,
            "_evaluate_multi_agent_entries",
            lambda _candidate: {"unanimous": False, "status": "REJECTED", "votes": []},
        )

        # Test POST /approve endpoint
        app_res = await client.post(
            f"/api/v1/agent/sessions/{session_id}/approve",
            json={"rationale": "Approved by academic coordinator"}
        )
        assert app_res.status_code == 409
        assert "all seven agents must approve" in app_res.text.lower()
