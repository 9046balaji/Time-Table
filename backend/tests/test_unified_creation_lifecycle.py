import pytest
from httpx import AsyncClient, ASGITransport
from main import app


from app.models.department import Department
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.section import Section
from app.models.time_slot import TimeSlot
import datetime


@pytest.mark.asyncio
async def test_unified_3_stage_creation_lifecycle(wizard_persistence_prerequisites):
    """Exercise persistence/audit/publish rejection after a MOCK policy decision.

    The separate unverified-policy case below uses the real, unmodified gate.
    """
    from app.core.database import async_session_factory
    from app.models.timetable import TimetableVersion, TimetableEntry
    from sqlalchemy import select, func

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post("/api/v1/solve/generate-from-wizard", json={
            "branch": "AIML", "year_level": "II Year", "sections": ["II AIML-A"],
            "preferred_block": "Block-VI (601-619)",
            "assignments": [
                {"subject_code": "DS", "subject_name": "Data Structures", "subject_type": "L",
                 "weekly_hours": 4, "faculty_name": "Dr. Faculty A"},
                {"subject_code": "DS(P)", "subject_name": "Data Structures Lab", "subject_type": "P",
                 "weekly_hours": 2, "continuous_slots": 2, "faculty_name": "Dr. Faculty A"},
                {"subject_code": "SFCDS", "subject_name": "Statistical Foundations", "subject_type": "L",
                 "weekly_hours": 4, "faculty_name": "Dr. Faculty B"},
            ],
        })
        assert response.status_code == 200, response.text
        candidate = response.json()
        assert candidate["status"] in {"OPTIMAL", "FEASIBLE"}, candidate
        version_id = candidate["version_id"]
        assert version_id is not None
        assert candidate["entries_count"] == 10
        async with async_session_factory() as session:
            version = await session.get(TimetableVersion, version_id)
            assert version is not None and version.is_current is False
            assert await session.scalar(select(func.count()).select_from(TimetableEntry).where(
                TimetableEntry.timetable_version_id == version_id)) == 10

        audit = await client.get(f"/api/v1/agent/multi-agent/audit?version_id={version_id}")
        assert audit.status_code == 200, audit.text
        assert {vote["agent"] for vote in audit.json()["votes"]} == {
            "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent", "TemporalFlowAgent",
            "StudentWelfareAgent", "LabTechInfraAgent", "ValidatorAgent",
        }
        publish = await client.post("/api/v1/agent/multi-agent/publish", json={
            # Pin the actual source and remove one entry deliberately. A magic
            # default source ID does not establish an incomplete candidate.
            "version_label": f"LIFECYCLE-V{version_id}", "source_version_id": version_id,
            "entries": candidate["entries"][:-1], "session_id": 1,
        })
        assert publish.status_code == 409, publish.text
        assert "complete schedule" in publish.json()["detail"]["message"].lower()
        assert publish.json()["detail"]["missing_slots_by_section"]


@pytest.mark.asyncio
async def test_unified_creation_rejects_unverified_hard_rule_matrix(async_db_session):
    dept = Department(code="ACSE", name="Advanced Computer Science & Engineering")
    ay = AcademicYear(year=2025, semester=1, label="2025-26 Sem I", start_date=datetime.date(2025, 7, 1), end_date=datetime.date(2026, 6, 30), is_current=True)
    async_db_session.add_all([dept, ay])
    await async_db_session.flush()

    br = Branch(dept_id=dept.id, code="AIML", name="Artificial Intelligence & Machine Learning")
    async_db_session.add(br)
    await async_db_session.flush()

    sec = Section(name="II AIML-A", label="A", branch_id=br.id, academic_year_id=ay.id, year_level=2)
    async_db_session.add(sec)

    slots = []
    for d in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
        for p in range(1, 9):
            slots.append(TimeSlot(day=d, period=p, start_time=datetime.time(8, 0), end_time=datetime.time(9, 0)))
    async_db_session.add_all(slots)
    await async_db_session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # STAGE 1: Fast AI Wizard Generation
        wizard_payload = {
            "branch": "AIML",
            "year_level": "II Year",
            "sections": ["II AIML-A"],
            "preferred_block": "Block-VI (601-619)",
            "max_daily_teaching_hours": 4,
            "max_classes_per_teacher_per_day": 4,
            "assignments": [
                {
                    "subject_code": "DS",
                    "subject_name": "Data Structures",
                    "subject_type": "L",
                    "weekly_hours": 4,
                    "faculty_name": "Dr. Faculty A"
                },
                {
                    "subject_code": "DS(P)",
                    "subject_name": "Data Structures Lab",
                    "subject_type": "P",
                    "weekly_hours": 2,
                    "continuous_slots": 2,
                    "faculty_name": "Dr. Faculty A"
                },
                {
                    "subject_code": "SFCDS",
                    "subject_name": "Statistical Foundations",
                    "subject_type": "L",
                    "weekly_hours": 4,
                    "faculty_name": "Dr. Faculty B"
                }
            ]
        }
        res_wiz = await client.post("/api/v1/solve/generate-from-wizard", json=wizard_payload)
        assert res_wiz.status_code == 200
        wiz_data = res_wiz.json()
        # The optimizer found a feasible candidate, but the independent gate
        # must reject publication while required academic rules lack authority
        # or verifiable capacity/enrolment metadata.
        assert wiz_data["solver_status"] in ("OPTIMAL", "FEASIBLE")
        assert wiz_data["status"] == "FAILED"
        assert wiz_data["validation_status"] == "REJECTED"
        assert wiz_data["publication_status"] == "FAILED"
        assert wiz_data["version_id"] is None
        assert wiz_data["entries_count"] == 0
        assert wiz_data["candidate_entries_count"] == 10
        assert wiz_data["is_complete"] is False

        matrix = wiz_data["constraint_matrix"]
        assert matrix["is_valid"] is False
        rules = matrix["rules"]
        assert rules["HC-05"]["status"] == "NOT_EVALUATED"
        assert "capacity" in rules["HC-05"]["evidence"].lower()
        assert rules["HC-09"]["status"] == "NOT_EVALUATED"
        assert rules["HC-12"]["status"] == "NOT_EVALUATED"
        assert rules["HC-14"]["status"] == "NOT_EVALUATED"
        assert rules["HC-15"]["status"] == "NOT_EVALUATED"
