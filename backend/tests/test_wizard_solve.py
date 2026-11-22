import pytest
import os
import sys
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.main import app

client = TestClient(app)


async def _seed_tenant_calendar_and_sections(section_names, year_level):
    """Persist tenant/year/calendar identities so wizard tests reach the solver gate."""
    from app.core.database import async_session_factory
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.section import Section
    from app.models.institution import Institution
    from datetime import date
    from sqlalchemy import select
    from wizard_persistence_support import ensure_synthetic_calendar

    async with async_session_factory() as session:
        institution = await session.get(Institution, 1)
        if institution is None:
            institution = Institution(id=1, name="Wizard test institution", short_name="WIZ")
            session.add(institution)
            await session.flush()
        if await session.get(AcademicYear, 1) is None:
            session.add(AcademicYear(
                id=1, institution_id=1, year=2026, semester=1,
                label="Wizard synthetic year", is_current=True,
                start_date=date(2026, 7, 1), end_date=date(2027, 6, 30),
            ))
            await session.flush()
        department = await session.scalar(select(Department).where(Department.code == "WIZ"))
        if department is None:
            department = Department(code="WIZ", name="Wizard test department")
            session.add(department)
            await session.flush()
        branch = await session.scalar(select(Branch).where(Branch.code == "AIML"))
        if branch is None:
            branch = Branch(code="AIML", name="AI and ML", dept_id=department.id)
            session.add(branch)
            await session.flush()
        for name in section_names:
            section = await session.scalar(select(Section).where(Section.name == name))
            if section is None:
                session.add(Section(
                    institution_id=1, name=name, label=name.rsplit("-", 1)[-1],
                    branch_id=branch.id, academic_year_id=1, year_level=year_level,
                    strength=40,
                ))
        faculty_names = {
            "Dr. S. Srikantha Reddy", "Dr. B. Sudha Rani", "P. Girija", "K. Nikhitha",
            "Mr. Mahendra Varma", "Dr. Eva Patel", "V. Amarnath", "A. Hruday Raj",
        }
        for name in faculty_names:
            exists = await session.scalar(select(Faculty.id).where(Faculty.name == name))
            if exists is None:
                session.add(Faculty(name=name, designation="Assistant Professor", dept_id=department.id))
        await ensure_synthetic_calendar(session, institution_id=1, academic_year_id=1)
        selected_sections = (await session.execute(
            select(Section).where(Section.name.in_(section_names))
        )).scalars().all()
        await session.commit()


async def _assert_saved_entries(response):
    from app.core.database import async_session_factory
    from app.models.timetable import TimetableEntry, TimetableVersion
    from sqlalchemy import select, func
    assert response["version_id"] is not None
    async with async_session_factory() as session:
        assert await session.get(TimetableVersion, response["version_id"]) is not None
        count = await session.scalar(select(func.count()).select_from(TimetableEntry).where(
            TimetableEntry.timetable_version_id == response["version_id"]))
        assert count == response["entries_count"]


def _assert_wizard_matrix_gate(response):
    """Only a complete hard-rule matrix may authorize persistence."""
    matrix = response["constraint_matrix"]
    assert response["solver_status"] in ("OPTIMAL", "FEASIBLE")
    assert response["candidate_entries_count"] > 0
    if matrix["is_valid"]:
        assert response["status"] in ("OPTIMAL", "FEASIBLE")
        assert response["validation_status"] == "VALIDATED"
        assert response["version_id"] is not None
        assert response["entries_count"] > 0
        return True

    assert response["status"] == "FAILED"
    assert response["validation_status"] == "REJECTED"
    assert response["publication_status"] == "FAILED"
    assert response["version_id"] is None
    assert response["entries_count"] == 0
    assert response["persisted_entry_count"] == 0
    assert any(
        rule["category"] == "HARD" and rule["status"] not in ("PASS", "NOT_APPLICABLE")
        for rule in matrix["rules"].values()
    )
    return False


@pytest.mark.asyncio
async def test_wizard_solve_endpoint_obeys_validation_matrix():
    await _seed_tenant_calendar_and_sections(["II AIML-A", "II AIML-B"], 2)
    payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A", "II AIML-B"],
        "preferred_block": "Block-VI (601-619)",
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DS",
                "subject_name": "Data Structures",
                "subject_type": "L",
                "faculty_name": "Dr. S. Srikantha Reddy",
                "weekly_hours": 3,
                "continuous_slots": 1
            },
            {
                "subject_code": "AI(P)",
                "subject_name": "Artificial Intelligence Lab",
                "subject_type": "P",
                "faculty_name": "Dr. B. Sudha Rani",
                "weekly_hours": 2,
                "continuous_slots": 2
            }
        ]
    }

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    if _assert_wizard_matrix_gate(data):
        await _assert_saved_entries(data)



@pytest.mark.asyncio
async def test_wizard_solve_multi_faculty_lab_obeys_validation_matrix():
    await _seed_tenant_calendar_and_sections(["II AIML-A", "II AIML-B"], 2)
    payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A", "II AIML-B"],
        "preferred_block": "Block-VI (601-619)",
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DS(P)",
                "subject_name": "Data Structures Lab",
                "subject_type": "P",
                "faculty_name": "Dr. S. Srikantha Reddy",
                "co_faculty": ["P. Girija", "K. Nikhitha", "Mr. Mahendra Varma"],
                "weekly_hours": 2,
                "continuous_slots": 2
            },
            {
                "subject_code": "DBMS",
                "subject_name": "Database Management Systems",
                "subject_type": "L",
                "faculty_name": "P. Girija",
                "weekly_hours": 3,
                "continuous_slots": 1
            }
        ]
    }

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    if _assert_wizard_matrix_gate(data):
        await _assert_saved_entries(data)
        from app.core.database import async_session_factory
        from app.models.faculty import Faculty
        from app.models.timetable import TimetableEntry
        from app.models.timetable_entry_faculty import TimetableEntryFaculty
        from sqlalchemy import select
        async with async_session_factory() as session:
            rows = (await session.execute(select(TimetableEntry.id, Faculty.name)
                .join(TimetableEntryFaculty, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
                .join(Faculty, Faculty.id == TimetableEntryFaculty.faculty_id)
                .where(TimetableEntry.timetable_version_id == data["version_id"], TimetableEntry.entry_type == "P"))).all()
        names_by_entry = {}
        for entry_id, name in rows:
            names_by_entry.setdefault(entry_id, set()).add(name)
        assert names_by_entry
        assert all(names == {"Dr. S. Srikantha Reddy", "P. Girija", "K. Nikhitha", "Mr. Mahendra Varma"}
                   for names in names_by_entry.values())



@pytest.mark.asyncio
async def test_wizard_solve_iii_year_with_minor_honors_obeys_validation_matrix():
    await _seed_tenant_calendar_and_sections(["III AIML-A", "III AIML-B"], 3)
    payload = {
        "branch": "AIML",
        "year_level": "III Year",
        "sections": ["III AIML-A", "III AIML-B"],
        "preferred_block": "AFTF High-GPU Labs",
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DL(P)",
                "subject_name": "Deep Learning Practical Lab",
                "subject_type": "P",
                "faculty_name": "Dr. Eva Patel",
                "co_faculty": ["V. Amarnath"],
                "weekly_hours": 2,
                "continuous_slots": 2
            },
            {
                "subject_code": "MINORHONOR",
                "subject_name": "Synchronized Minors / Honors",
                "subject_type": "P",
                "faculty_name": "A. Hruday Raj",
                "weekly_hours": 2,
                "continuous_slots": 2
            }
        ]
    }

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()

    _assert_wizard_matrix_gate(data)


@pytest.mark.asyncio
async def test_wizard_fresh_generation_does_not_persist_unverified_candidate():

    await _seed_tenant_calendar_and_sections(["II AIML-A"], 2)

    from app.core.database import async_session_factory
    from app.models.timetable import TimetableVersion, TimetableEntry
    from sqlalchemy import select, func

    async with async_session_factory() as db:
        versions_before = await db.scalar(select(func.count()).select_from(TimetableVersion)) or 0
        entries_before = await db.scalar(select(func.count()).select_from(TimetableEntry)) or 0

    payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A"],
        "preferred_block": "Block-VI (601-619)",
        "generation_mode": "fresh",
        "is_incremental": False,
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [
            {
                "subject_code": "DS",
                "subject_name": "Data Structures",
                "subject_type": "L",
                "faculty_name": "Dr. S. Srikantha Reddy",
                "weekly_hours": 3,
                "continuous_slots": 1
            },
            {
                "subject_code": "AI(P)",
                "subject_name": "Artificial Intelligence Lab",
                "subject_type": "P",
                "faculty_name": "Dr. B. Sudha Rani",
                "weekly_hours": 2,
                "continuous_slots": 2
            }
        ]
    }

    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(section_names=payload["sections"], assignments=payload["assignments"])
    response = client.post("/api/v1/solve/generate-from-wizard", json=payload)
    assert response.status_code == 200
    data = response.json()
    valid = _assert_wizard_matrix_gate(data)

    async with async_session_factory() as db:
        versions_after = await db.scalar(select(func.count()).select_from(TimetableVersion)) or 0
        entries_after = await db.scalar(select(func.count()).select_from(TimetableEntry)) or 0
        if valid:
            assert versions_after == versions_before + 1
            assert entries_after > entries_before
            assert data["version_id"] is not None
            version = await db.get(TimetableVersion, data["version_id"])
            assert version is not None and version.is_current is False
            assert version.version_label.startswith("V")
            entries = (await db.execute(select(TimetableEntry).where(
                TimetableEntry.timetable_version_id == data["version_id"]
            ))).scalars().all()
            assert entries
            assert all(entry.subject_id is not None for entry in entries)
            from app.models.timetable_entry_faculty import TimetableEntryFaculty
            faculty_links = await db.scalar(
                select(func.count(TimetableEntryFaculty.id))
                .join(TimetableEntry, TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id)
                .where(TimetableEntry.timetable_version_id == data["version_id"])
            )
            assert (faculty_links or 0) > 0
        else:
            assert versions_after == versions_before
            assert entries_after == entries_before


@pytest.mark.asyncio
async def test_wizard_branch_version_clones_faculty_links_only_after_validation(wizard_persistence_prerequisites):
    from app.core.database import async_session_factory
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from sqlalchemy import select

    base_payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A"],
        "generation_mode": "fresh",
        "is_incremental": False,
        "assignments": [{
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "faculty_name": "Dr. S. Srikantha Reddy",
            "weekly_hours": 3,
            "continuous_slots": 1,
        }],
    }
    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(
        section_names=base_payload["sections"], assignments=base_payload["assignments"]
    )
    base_response = client.post("/api/v1/solve/generate-from-wizard", json=base_payload)
    assert base_response.status_code == 200
    base_data = base_response.json()
    if not _assert_wizard_matrix_gate(base_data):
        async with async_session_factory() as db:
            assert await db.scalar(select(TimetableVersion.id).where(TimetableVersion.is_current.is_(True))) is None
        return

    base_version_id = base_data["version_id"]

    def faculty_rows(version_id):
        return select(
            TimetableEntry.section_id,
            TimetableEntry.subject_id,
            TimetableEntry.time_slot_id,
            TimetableEntry.room_id,
            TimetableEntry.entry_type,
            TimetableEntry.span_periods,
            TimetableEntryFaculty.faculty_id,
            TimetableEntryFaculty.role_type,
        ).join(
            TimetableEntryFaculty,
            TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id,
        ).where(TimetableEntry.timetable_version_id == version_id)

    async with async_session_factory() as db:
        source_rows = set((await db.execute(faculty_rows(base_version_id))).all())
    assert source_rows

    branch_payload = {
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-B"],
        "generation_mode": "incremental",
        "is_incremental": True,
        "target_version_id": base_version_id,
        "branch_new_version": True,
        "assignments": [{
            "subject_code": "DBMS",
            "subject_name": "Database Management Systems",
            "subject_type": "L",
            "faculty_name": "P. Girija",
            "weekly_hours": 3,
            "continuous_slots": 1,
        }],
    }
    await configure_wizard_source_demand(
        section_names=branch_payload["sections"], assignments=branch_payload["assignments"]
    )
    branch_response = client.post("/api/v1/solve/generate-from-wizard", json=branch_payload)
    assert branch_response.status_code == 200
    branch_data = branch_response.json()
    if not _assert_wizard_matrix_gate(branch_data):
        async with async_session_factory() as db:
            assert set((await db.execute(faculty_rows(base_version_id))).all()) == source_rows
        return

    branch_version_id = branch_data["version_id"]
    assert branch_version_id != base_version_id
    async with async_session_factory() as db:
        branch_rows = set((await db.execute(faculty_rows(branch_version_id))).all())
        assert {row for row in branch_rows if row[0] in {source[0] for source in source_rows}} == source_rows
        assert set((await db.execute(faculty_rows(base_version_id))).all()) == source_rows



