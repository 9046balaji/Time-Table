import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import func, select
from main import app
from app.core.database import async_session_factory
from app.models.academic_year import AcademicYear
from app.models.timetable import TimetableEntry, TimetableVersion


async def _seed_source_timetable_version() -> int:
    """Create a real tenant-owned version so repair approval exercises its source guard."""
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
async def test_create_agent_session_and_room_failure_event(monkeypatch):
    source_version_id = await _seed_source_timetable_version()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session_response = await client.post(
            "/api/v1/agent/sessions",
            json={
                "goal": "Repair timetable after room outage",
                "priority": ["final_year", "hard_constraints"],
            },
        )
        assert session_response.status_code == 200, session_response.text
        session_data = session_response.json()
        assert session_data["goal"] == "Repair timetable after room outage"
        assert "id" in session_data

        event_response = await client.post(
            "/api/v1/agent/simulate-room-failure",
            json={
                "session_id": session_data["id"],
                "room_code": "AFTF-12",
                "severity": "high",
                "affected_sections": ["III AIML-A", "III AIML-B"],
            },
        )
        assert event_response.status_code == 200, event_response.text
        data = event_response.json()
        assert data["event_type"] == "ROOM_UNAVAILABLE"
        assert data["severity"] == "high"
        assert data["room_code"] == "AFTF-12"
        assert data["affected_sections"] == ["III AIML-A", "III AIML-B"]
        assert "summary" in data

        repair_response = await client.post(
            f"/api/v1/agent/sessions/{session_data['id']}/repair-suggestion",
            json={
                "room_code": "AFTF-12",
                "affected_sections": ["III AIML-A", "III AIML-B"],
                "proposed_room": "604",
                "risk_level": "medium",
                "reason": "Shift affected labs to the nearest available classroom-lab block.",
            },
        )
        assert repair_response.status_code == 200, repair_response.text
        repair_data = repair_response.json()
        assert repair_data["event_type"] == "REPAIR_SUGGESTED"
        assert repair_data["payload"]["proposed_room"] == "604"
        assert repair_data["payload"]["risk_level"] == "medium"

        # Isolate the persistence identity guard from fixture-dependent agent
        # votes; this test asserts that a candidate mismatch is reported as a
        # non-write even after the approval gate passes.
        import app.api.v1.agent as agent_api
        monkeypatch.setattr(
            agent_api,
            "_evaluate_multi_agent_entries",
            lambda _candidate: {"unanimous": True, "status": "APPROVED", "votes": []},
        )

        decision_response = await client.post(
            f"/api/v1/agent/sessions/{session_data['id']}/repair-decision",
            json={
                "decision": "approved",
                "rationale": "The swap keeps all critical labs in the same teaching block.",
            },
        )
        # The approval gate accepted the repair candidate, but the apply step
        # refused it because the candidate did not preserve the exact source
        # entry identity set. The route must report that truthful non-write
        # outcome rather than claim application or attribute it to dissent.
        assert decision_response.status_code == 200, decision_response.text
        decision = decision_response.json()
        assert decision["payload"]["decision"] == "approved"
        assert decision["payload"]["apply_result"] is None
        assert decision["payload"]["apply_error"]
        assert "NOT applied" in decision["summary"]
        async with async_session_factory() as db:
            persisted_count = await db.scalar(
                select(func.count()).select_from(TimetableEntry).where(
                    TimetableEntry.institution_id == 1,
                    TimetableEntry.timetable_version_id == source_version_id,
                )
            )
        assert persisted_count == 0

        validation_response = await client.post(
            f"/api/v1/agent/sessions/{session_data['id']}/repair-validation",
            json={
                "room_code": "604",
                "affected_sections": ["III AIML-A", "III AIML-B"],
                "check_type": "room_capacity_and_conflict",
            },
        )
        assert validation_response.status_code == 200, validation_response.text
        validation_data = validation_response.json()
        assert validation_data["event_type"] == "REPAIR_VALIDATION"
        assert validation_data["payload"]["passed"] is True
        assert validation_data["payload"]["session_id"] == session_data["id"]
