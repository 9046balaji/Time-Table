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
    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(
        section_names=["II AIML-A"],
        assignments=[
            {"subject_code": "DS", "subject_type": "L", "weekly_hours": 4,
             "faculty_name": "Dr. Faculty A"},
            {"subject_code": "DS(P)", "subject_type": "P", "weekly_hours": 2,
             "faculty_name": "Dr. Faculty A"},
            {"subject_code": "SFCDS", "subject_type": "L", "weekly_hours": 4,
             "faculty_name": "Dr. Faculty B"},
            {"subject_code": "LIBRARY", "subject_type": "LIBRARY", "weekly_hours": 1,
             "faculty_name": ""},
        ],
    )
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
                {"subject_code": "LIBRARY", "subject_name": "Library", "subject_type": "LIBRARY",
                 "weekly_hours": 1, "faculty_name": ""},
            ],
        })
        assert response.status_code == 200, response.text
        candidate = response.json()
        assert candidate["status"] in {"OPTIMAL", "FEASIBLE"}, candidate
        version_id = candidate["version_id"]
        assert version_id is not None
        assert candidate["entries_count"] == 11
        async with async_session_factory() as session:
            version = await session.get(TimetableVersion, version_id)
            assert version is not None and version.is_current is False
            assert await session.scalar(select(func.count()).select_from(TimetableEntry).where(
                TimetableEntry.timetable_version_id == version_id)) == 11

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
async def test_unified_creation_rejects_unverified_hard_rule_matrix():
    from app.core.database import async_session_factory
    async with async_session_factory() as async_db_session:
        dept = Department(code="ACSE", name="Advanced Computer Science & Engineering")
        ay = AcademicYear(year=2025, semester=1, label="2025-26 Sem I", start_date=datetime.date(2025, 7, 1), end_date=datetime.date(2026, 6, 30), is_current=True)
        async_db_session.add_all([dept, ay])
        await async_db_session.flush()

        br = Branch(dept_id=dept.id, code="AIML", name="Artificial Intelligence & Machine Learning")
        async_db_session.add(br)
        await async_db_session.flush()

        sec = Section(institution_id=1, name="II AIML-A", label="A", branch_id=br.id,
                      academic_year_id=ay.id, year_level=2)
        async_db_session.add(sec)
        await async_db_session.flush()

        from app.models.faculty import Faculty
        from app.models.subject import Subject
        from app.models.section_subject import SectionSubject
        ds = Subject(institution_id=1, code="DS", full_name="Data Structures", slot_type="L", dept_id=dept.id)
        ds_lab = Subject(institution_id=1, code="DS(P)", full_name="Data Structures Lab", slot_type="P", is_lab=True, dept_id=dept.id)
        sfcds = Subject(institution_id=1, code="SFCDS", full_name="Statistical Foundations", slot_type="L", dept_id=dept.id)
        library = Subject(institution_id=1, code="LIBRARY", full_name="Library", slot_type="LIBRARY", dept_id=dept.id)
        faculty_a = Faculty(institution_id=1, name="Dr. Faculty A", designation="Assistant Professor", dept_id=dept.id)
        faculty_b = Faculty(institution_id=1, name="Dr. Faculty B", designation="Assistant Professor", dept_id=dept.id)
        async_db_session.add_all([ds, ds_lab, sfcds, library, faculty_a, faculty_b])
        await async_db_session.flush()
        async_db_session.add_all([
            SectionSubject(institution_id=1, section_id=sec.id, subject_id=ds.id,
                           lecture_slots_needed=4, tutorial_slots_needed=0, lab_slots_needed=0,
                           lecture_faculty_id=faculty_a.id),
            SectionSubject(institution_id=1, section_id=sec.id, subject_id=ds_lab.id,
                           lecture_slots_needed=0, tutorial_slots_needed=0, lab_slots_needed=2,
                           lab_lead_faculty_id=faculty_a.id),
            SectionSubject(institution_id=1, section_id=sec.id, subject_id=sfcds.id,
                           lecture_slots_needed=4, tutorial_slots_needed=0, lab_slots_needed=0,
                           lecture_faculty_id=faculty_b.id),
            SectionSubject(institution_id=1, section_id=sec.id, subject_id=library.id,
                           lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0),
        ])

        slots = []
        for d in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
            for p in range(1, 9):
                slots.append(TimeSlot(day=d, period=p, start_time=datetime.time(8, 0), end_time=datetime.time(9, 0)))
        async_db_session.add_all(slots)
        from wizard_persistence_support import ensure_synthetic_calendar
        await ensure_synthetic_calendar(async_db_session, institution_id=1, academic_year_id=ay.id)
        from wizard_persistence_support import seed_approved_policy_bundle
        await seed_approved_policy_bundle(
            async_db_session,
            institution_id=1,
            academic_year_id=ay.id,
            section_ids={int(sec.id)},
            year_levels={2},
            quota_by_section={int(sec.id): 11},
            policy_overrides={"LIBRARY": {
                "required_periods_by_section": {str(sec.id): 1},
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            }},
        )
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
                },
                {
                    "subject_code": "LIBRARY",
                    "subject_name": "Library",
                    "subject_type": "LIBRARY",
                    "weekly_hours": 1,
                    "faculty_name": ""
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
        assert wiz_data["candidate_entries_count"] == 11
        assert wiz_data["is_complete"] is False

        matrix = wiz_data["constraint_matrix"]
        rules = matrix["rules"]
        # With authoritative room_master metadata now evaluated by ConflictChecker,
        # HC-06 passes for lab-typed venues while VenueBlockAgent still blocks publication
        # when legacy room-name heuristics disagree.
        assert rules["HC-06"]["status"] == "PASS"
        assert rules["HC-09"]["status"] == "NOT_APPLICABLE"
        # Exact canonical demand and its synthetic quota are aligned; HC-12
        # should therefore pass. HC-05 remains the independent hard rule that
        # rejects this candidate because no trusted capacity was recorded.
        assert rules["HC-12"]["status"] == "PASS"
        assert rules["HC-14"]["status"] in {"PASS", "NOT_APPLICABLE"}
        assert rules["HC-15"]["status"] == "NOT_APPLICABLE"
