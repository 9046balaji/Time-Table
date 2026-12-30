import pytest
from datetime import time
from httpx import AsyncClient, ASGITransport
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import app
from app.core.database import async_session_factory
from app.models.academic_year import AcademicYear
from app.models.timetable import TimetableVersion
from app.models.department import Department
from app.models.branch import Branch
from app.models.section import Section
from app.models.subject import Subject
from app.models.section_subject import SectionSubject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry
from app.services.wizard_generation_provenance import build_period_config_snapshot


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
        department = Department(institution_id=1, code="CONS-ACSE", name="Consensus Test Dept")
        db.add(department)
        await db.flush()
        branch = Branch(institution_id=1, dept_id=department.id, code="CONS-CSE", name="Consensus Test Branch")
        db.add(branch)
        await db.flush()
        section = Section(
            institution_id=1,
            name="II-CONS-A",
            label="A",
            year_level=2,
            branch_id=branch.id,
            academic_year_id=year.id,
            is_active=True,
        )
        subject = Subject(
            institution_id=1,
            dept_id=department.id,
            code="CONS-TUT-101",
            full_name="Consensus Tutorial",
            lecture_hours=0,
            tutorial_hours=1,
            lab_hours=0,
            slot_type="T",
        )
        slot = TimeSlot(
            institution_id=1,
            day="MON",
            period=1,
            start_time=time(8, 0),
            end_time=time(8, 50),
        )
        db.add_all([section, subject, slot])
        await db.flush()
        db.add(SectionSubject(
            institution_id=1,
            section_id=section.id,
            subject_id=subject.id,
            lecture_slots_needed=0,
            tutorial_slots_needed=1,
            lab_slots_needed=0,
        ))
        version = TimetableVersion(
            institution_id=1,
            academic_year_id=year.id,
            version_label="TEST-SOURCE",
            is_current=True,
            source="MANUAL",
            period_config_snapshot=build_period_config_snapshot(
                institution_id=1,
                academic_year_id=year.id,
                shift_code="REGULAR",
                calendar_status="TEST",
                teaching_slots=[{
                    "day": "MON", "period": 1, "shift_id": "REGULAR",
                    "start_time": "08:00", "end_time": "08:50",
                    "start_minutes": 480, "end_minutes": 530,
                }],
                blocked_intervals=[],
            ),
            constraint_config_snapshot={},
        )
        db.add(version)
        await db.flush()
        db.add(TimetableEntry(
            institution_id=1,
            timetable_version_id=version.id,
            section_id=section.id,
            subject_id=subject.id,
            time_slot_id=slot.id,
            entry_type="T",
        ))
        await db.commit()
        return int(version.id)


@pytest.mark.asyncio
async def test_phase2_dynamic_consensus_and_approval_endpoints(monkeypatch):
    version_id = await _seed_source_timetable_version()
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
            json={"session_id": session_id, "target_code": "604", "affected_sections": ["II AIML-A"], "version_id": version_id},
        )
        assert rf_res.status_code == 200

        # Request repair suggestion
        sug_res = await client.post(
            f"/api/v1/agent/sessions/{session_id}/repair-suggestion",
            json={"room_code": "604", "affected_sections": ["II AIML-A"], "risk_level": "high", "version_id": version_id},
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
